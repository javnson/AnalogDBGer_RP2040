"""Windows mapping daemon. The SCM wrapper and foreground mode use the same loop."""
import argparse
import asyncio
import base64
import configparser
from collections import Counter
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import sys

from backend import FEATURES, Probe, connected, policy, validate
from children import Child, SPECS
import usbip_server
import xvc

LOG=logging.getLogger("probe")
USBIP=Path(os.getenv("ProgramFiles","C:/Program Files"))/"USBip/usbip.exe"

async def usbip(*args):
    proc=await asyncio.to_thread(subprocess.run,[str(USBIP),*args],capture_output=True,
                                 timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise OSError((proc.stdout+proc.stderr).decode(errors="replace").strip() or f"usbip exit {proc.returncode}")

class Manager:
    def __init__(self,config,state):
        self.rules={}
        self.policy_errors={}
        conflicts=set()
        for f in sorted(config.glob("*.ini")):
            try:
                key,rule=policy(f)
                if key in self.rules or key in conflicts:
                    conflicts.add(key)
                    self.rules.pop(key,None)
                    raise ValueError("Duplicate USB product policy")
                self.rules[key]=rule
            except (KeyError,ValueError,OSError,configparser.Error) as ex:
                self.policy_errors[f.name]=str(ex)
                LOG.error("Policy %s: %s",f.name,ex)
        if not self.rules and not self.policy_errors:
            self.policy_errors["policies"]="No product INI installed"
        state.mkdir(parents=True,exist_ok=True)
        self.file=state/"boards.json"
        self.saved=json.loads(self.file.read_text()) if self.file.exists() else {}
        self.boards={}; self.children={}; self.errors={}
        self.lock=asyncio.Lock()

    def save(self):
        tmp=self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.saved,indent=2))
        tmp.replace(self.file)

    def slot(self,serial):
        if serial not in self.saved:
            used={v["slot"] for v in self.saved.values()}
            number=next((i for i in range(1,8000) if i not in used),None)
            if number is None: raise ValueError("Device registry is full")
            self.saved[serial]={"slot":number}
            self.save()
        return self.saved[serial]["slot"]

    async def remove(self,b,f):
        child=b["children"].pop(f,None)
        if child:
            self.children.pop(child.bus,None)
            if child.writer:
                child.writer.close()
                for _ in range(40):
                    if child.writer is None: break
                    await asyncio.sleep(.025)
        if f=="xilinx_xvc" and b.get("stop"):
            await b.pop("stop")()
            b.pop("port",None)

    async def apply(self,b,names):
        names=validate(names)
        p=b["p"]
        old=list(b["enabled"])
        mask=sum(1<<FEATURES.index(f) for f in names)
        old_mask=sum(1<<FEATURES.index(f) for f in old)
        await p.call(0,2,bytes([mask | old_mask]))
        try:
            for f in names:
                if f in old: continue
                if f in SPECS:
                    if f in ("al_link","xds110") and any(
                            c.feature==f and c.probe.serial[-8:]==p.serial[-8:] for c in self.children.values()):
                        raise ValueError(f"{f}: duplicate virtual serial")
                    c=Child(p,f,8*b["slot"]+FEATURES.index(f)+1)
                    b["children"][f]=self.children[c.bus]=c
                    await usbip("attach","-r","127.0.0.1","-b",c.bus)
                elif f=="xilinx_xvc":
                    b["port"],b["stop"]=await xvc.listener(p,10000+b["slot"])
            for f in old:
                if f not in names: await self.remove(b,f)
            if old_mask & ~mask:
                await p.call(0,2,bytes([mask]))
            b["enabled"]=names
        except BaseException:
            for f in names:
                if f not in old: await self.remove(b,f)
            await p.call(0,2,bytes([old_mask]))
            raise

    async def drop(self,s):
        b=self.boards.pop(s)
        for f in list(FEATURES): await self.remove(b,f)
        try: await b["p"].call(0,2,b"\0")
        except (ValueError,OSError): pass
        b["p"].io.close()

    async def scan(self):
        while True:
            try:
                ports=await asyncio.to_thread(lambda:list(connected(self.rules)))
                counts=Counter(p.serial_number for p,_ in ports)
                async with self.lock:
                    for s,b in list(self.boards.items()):
                        if counts[s]!=1 or b["p"].dead: await self.drop(s)
                    self.errors={s:"Duplicate physical serial" for s,n in counts.items() if n>1}
                    for port,rule in ports:
                        s=port.serial_number
                        if counts[s]!=1: continue
                        if s in self.boards:
                            b=self.boards[s]
                            for c in b["children"].values():
                                if not c.writer:
                                    try: await usbip("attach","-r","127.0.0.1","-b",c.bus)
                                    except OSError as ex: self.errors[s]=str(ex)
                            if not b.get("pending"): continue
                        else:
                            try:
                                p=Probe(port)
                                try:
                                    info=(await p.call(0,1)).decode()
                                    if info!="ADB2 2.0 63": raise ValueError(f"Incompatible firmware {info}")
                                    slot=self.slot(s)
                                except BaseException:
                                    p.io.close()
                                    raise
                                b=self.boards[s]=dict(p=p,rule=rule,slot=slot,enabled=[],children={},pending=True)
                            except (OSError,ValueError) as ex:
                                self.errors[s]=str(ex); continue
                        names=rule["enabled"] if rule["mode"]=="production" else self.saved[s].get("enabled",[])
                        try:
                            await self.apply(b,names)
                            b["pending"]=False
                        except (OSError,ValueError,subprocess.SubprocessError) as ex: self.errors[s]=str(ex)
            except Exception:
                LOG.exception("Discovery")
            await asyncio.sleep(1)

    def status(self):
        return {"boards":[dict(serial=s,name=b["rule"]["name"],mode=b["rule"]["mode"],version=b["rule"]["version"],
                               enabled=b["enabled"],xvc=b.get("port"), mapped=[f for f,c in b["children"].items() if c.writer],
                               error=self.errors.get(s,"")) for s,b in self.boards.items()],
                "errors":{**self.policy_errors,**self.errors}}

    async def api(self,r,w):
        try:
            req=json.loads(await asyncio.wait_for(r.readline(),10))
            op=req["op"]
            if op=="status": value=self.status()
            else:
                async with self.lock:
                    s=req["serial"]; b=self.boards.get(s)
                    if not b: raise ValueError("Device disconnected")
                    if op=="apply":
                        if b["rule"]["mode"]!="professional": raise ValueError("Production policy is read-only")
                        await self.apply(b,req["enabled"])
                        self.saved[s]["enabled"]=b["enabled"]; self.save()
                        b["pending"]=False; value=self.status()
                    elif op in ("ice40","ice40_nor"):
                        if "ice40" not in b["enabled"]: raise ValueError("iCE40 disabled")
                        data=base64.b64decode(req["data"],validate=True)
                        if not (0<len(data)<=128*1024): raise ValueError("Bitstream size")
                        p=b["p"]
                        try:
                            nor=op=="ice40_nor"
                            await p.call(5,5 if nor else 1,len(data).to_bytes(4,"little") if nor else b"")
                            chunk=4096 if nor else 2048
                            for pos in range(0,len(data),chunk): await p.call(5,6 if nor else 2,data[pos:pos+chunk])
                            await p.call(5,7 if nor else 3)
                        finally: await p.call(5,0)
                        value={"bytes":len(data)}
                    else: raise ValueError("Unknown request")
            reply={"ok":value}
        except Exception as ex:
            reply={"error":str(ex)}
        try:
            w.write(json.dumps(reply).encode()+b"\n"); await w.drain()
        finally: w.close()

async def main(args):
    manager=Manager(args.config,args.state)
    async with await usbip_server.listen(manager.children), await asyncio.start_server(
            manager.api,"127.0.0.1",47631,limit=190000):
        task=asyncio.create_task(manager.scan())
        try:
            while not args.stop_file or not args.stop_file.exists(): await asyncio.sleep(.25)
        finally:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
            for s in list(manager.boards): await manager.drop(s)

if __name__=="__main__":
    if sys.argv[1:]==["--signal-stop"]:
        Path("state/stop").touch()
        sys.exit(0)
    if len(sys.argv)==4 and sys.argv[1] in ("--install-policy","--check-policy"):
        src,directory=map(Path,sys.argv[2:])
        (vid,pid),rule=policy(src)
        dest=directory/f"{vid:04x}-{pid:04x}.ini"
        for other in directory.glob("*.ini"):
            if other!=dest and policy(other)[0]==(vid,pid):
                if other.stem==rule["mode"] and policy(other)[1]["mode"]==rule["mode"]:
                    dest=other
                else:
                    raise ValueError(f"Duplicate product in {other}")
        if sys.argv[1]=="--check-policy": sys.exit(0)
        tmp=dest.with_suffix(".tmp")
        tmp.write_bytes(src.read_bytes())
        tmp.replace(dest)
        sys.exit(0)
    parser=argparse.ArgumentParser()
    parser.add_argument("--config",type=Path,required=True)
    parser.add_argument("--state",type=Path,required=True)
    parser.add_argument("--stop-file",type=Path)
    args=parser.parse_args()
    args.state.mkdir(parents=True,exist_ok=True)
    if args.stop_file: args.stop_file.unlink(missing_ok=True)
    logging.basicConfig(level=logging.INFO,handlers=[RotatingFileHandler(args.state/"service.log",maxBytes=500000,backupCount=2)])
    try: asyncio.run(main(args))
    except Exception:
        LOG.exception("Service startup"); raise

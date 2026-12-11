import asyncio
import struct

HDR=struct.Struct("!HHI")
URB=struct.Struct("!5I")

async def urbs(reader,writer,child):
    pending={}
    locks={}
    async def submit(seq,ep,n,setup,payload):
        try:
            async with locks.setdefault(ep,asyncio.Lock()):
                if ep in (0,128):
                    result=await child.control(setup,payload)
                else:
                    result=await child.transfer(ep,n,payload)
                count=len(result) if ep&128 else len(payload)
                status=0
        except (ValueError,OSError):
            status,count,result=-32,0,b""
        if pending.pop(seq,None) is not None:
            writer.write(URB.pack(3,seq,0,0,0)+struct.pack("!iiiii8x",status,count,0,0,0)+result)
            await writer.drain()
    try:
        while True:
            raw=await reader.readexactly(48)
            cmd,seq,dev,direction,ep=URB.unpack_from(raw)
            if dev!=0x10000+child.number or direction>1: raise ValueError("URB address")
            if cmd==2:
                gone=pending.pop(struct.unpack_from("!I",raw,20)[0],None)
                if gone: gone.cancel()
                writer.write(URB.pack(4,seq,0,0,0)+struct.pack("!i24x",-104 if gone else 0))
                await writer.drain(); continue
            n=struct.unpack_from("!i",raw,24)[0]
            if cmd!=1 or not 0<=n<=1048576 or seq in pending or len(pending)>=128: raise ValueError("URB")
            payload=b"" if direction else await reader.readexactly(n)
            pending[seq]=asyncio.create_task(submit(seq,ep|(direction<<7),n,raw[40:],payload))
    finally:
        tasks=list(pending.values()); pending.clear()
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)

async def listen(children):
    async def client(r,w):
        child=None
        try:
            ver,cmd,status=HDR.unpack(await asyncio.wait_for(r.readexactly(8),5))
            if ver!=0x111 or status: return
            if cmd==0x8005:
                w.write(HDR.pack(ver,5,0)+struct.pack("!I",len(children)))
                for c in children.values():
                    w.write(c.info()+b"".join(bytes((*it,0)) for it in c.classes))
            elif cmd==0x8003:
                bus=(await r.readexactly(32)).rstrip(b"\0").decode("ascii")
                c=children.get(bus)
                if c is None or c.writer: w.write(HDR.pack(ver,3,1))
                else:
                    child=c; c.writer=w; c.reset()
                    w.write(HDR.pack(ver,3,0)+c.info()); await w.drain()
                    await urbs(r,w,c)
            await w.drain()
        except (ValueError,OSError,asyncio.IncompleteReadError,TimeoutError):
            pass
        finally:
            if child:
                try: await child.call(0)
                except (OSError,ValueError): pass
                child.writer=None
            w.close()
    return await asyncio.start_server(client,"127.0.0.1",3240)

"""Descriptor sets and endpoint state for each independently enumerated child."""
import asyncio
import struct
from backend import FEATURES

REPORT=bytes.fromhex("06 00 ff 09 01 a1 01 15 00 26 ff 00 75 08 95 40 09 01 81 02 95 40 09 01 91 02 c0")
CDC=bytes.fromhex("08 0b 00 02 02 02 01 00 09 04 00 00 01 02 02 01 00 "
                  "05 24 00 20 01 05 24 01 00 01 04 24 02 02 05 24 06 00 01 "
                  "07 05 81 03 10 00 10 09 04 01 00 02 0a 00 00 00 "
                  "07 05 01 02 40 00 00 07 05 84 02 40 00 00")
AL=bytes.fromhex("09 04 00 00 03 ff 00 00 00 07 05 82 02 40 00 00 07 05 06 02 40 00 00 07 05 08 02 40 00 00")
HID=bytes.fromhex("09 04 00 00 02 03 00 00 00 09 21 11 01 00 01 22")+struct.pack("<H",len(REPORT))+bytes.fromhex("07 05 03 03 40 00 01 07 05 83 03 40 00 01")
XDS=CDC+bytes.fromhex("09 04 02 00 02 ff 00 00 00 07 05 02 02 40 00 00 07 05 83 02 40 00 00")
SPECS={
    "al_link":(0x336c,0x1001,0x7934,"Anlogic AL-Link",AL,[(255,0,0)]),
    "cmsis_dap":(0x1209,0x0003,0x0200,"Pico CMSIS-DAP",HID,[(3,0,0)]),
    "xds110":(0x0451,0xbef3,0x0100,"XDS110 Debug Probe",XDS,[(2,2,1),(10,0,0),(255,0,0)]),
    "cdc_uart":(0x1209,0x0004,0x0200,"Pico UART",CDC,[(2,2,1),(10,0,0)])}

class Child:
    def __init__(self,probe,feature,number):
        self.probe,self.feature,self.number=probe,feature,number
        self.channel=FEATURES.index(feature)+1
        self.vid,self.pid,rev,self.name,interfaces,self.classes=SPECS[feature]
        self.rev=rev
        self.serial=probe.serial[-8:] if feature=="xds110" else probe.serial+"-"+str(self.channel)
        if feature=="al_link":
            self.serial=probe.serial[-8:]+"-AL"
        self.bus=f"1-{number}"
        self.device_class=(239,2,1) if feature=="xds110" else (2,0,0) if feature=="cdc_uart" else (0,0,0)
        self.device=struct.pack("<BBH4BHHH4B",18,1,512,*self.device_class,64,self.vid,self.pid,rev,1,2,3,1)
        self.config=struct.pack("<BBH5B",9,2,len(interfaces)+9,len(self.classes),1,0,128,50)+interfaces
        self.writer=None
        self.reset()

    def reset(self):
        self.responses=bytearray()
        self.event=asyncio.Event()
        self.partial=bytearray()
        self.line=bytes.fromhex("00 c2 01 00 00 00 08")
        self.uart_ready=False

    def info(self):
        return struct.pack("!256s32sIIIHHH6B",("/pico/"+self.serial).encode(),self.bus.encode(),
                           1,self.number,2,self.vid,self.pid,self.rev,*self.device_class,1,1,len(self.classes))

    async def call(self,op,data=b""):
        return await self.probe.call(self.channel,op,data)

    async def control(self,setup,data):
        bm,req,val,idx,n=struct.unpack("<BBHHH",setup)
        if req==6 and bm in (128,129):
            kind,num=divmod(val,256)
            if kind==1: return self.device[:n]
            if kind==2: return self.config[:n]
            if kind==3:
                if num==0: return b"\x04\x03\x09\x04"[:n]
                if num not in (1,2,3): raise ValueError("string")
                label=("AnalogDBGer",self.name,self.serial)[num-1].encode("utf-16-le")
                return (bytes([len(label)+2,3])+label)[:n]
            if kind==0x22 and self.feature=="cmsis_dap": return REPORT[:n]
            if kind==0x21 and self.feature=="cmsis_dap": return HID[9:18][:n]
        if bm in (128,129,130) and req==0: return bytes(2)[:n]
        if (bm,req)==(128,8): return b"\1"[:n]
        if (bm,req)==(129,10): return b"\0"[:n]
        if (bm,req) in ((0,5),(0,9),(1,11),(2,1)) and n==0: return b""
        if self.feature in ("cdc_uart","xds110") and idx==0:
            if (bm,req)==(0xa1,0x21): return self.line[:n]
            if (bm,req)==(0x21,0x20) and n==len(data)==7:
                if self.feature=="cdc_uart": await self.call(1,data); self.uart_ready=True
                self.line=data
                return b""
            if bm==0x21 and req in (0x22,0x23): return b""
        if self.feature=="cmsis_dap" and bm==0x21:
            if req in (10,11): return b""
            if req==9:
                await self.transfer(3,n,data)
                return b""
        raise ValueError("Unsupported control request")

    def queue(self,data):
        if len(self.responses)+len(data)>1024*1024: raise ValueError("Endpoint queue full")
        self.responses.extend(data)
        self.event.set()

    async def transfer(self,ep,n,data):
        if not n: return b""
        f=self.feature
        if f=="al_link" and ep==8:
            await self.call(1,data); return b""
        if f=="al_link" and ep==6:
            for i in range(0,n,2048): self.queue(await self.call(2,data[i:i+2048]))
            return b""
        if f=="cmsis_dap" and ep==3 and n<=64:
            self.queue((await self.call(1,data)).ljust(64,b"\0")); return b""
        if f=="xds110" and ep==2:
            self.partial.extend(data)
            while len(self.partial)>=3:
                magic,size=struct.unpack_from("<BH",self.partial)
                if magic!=42 or not 1<=size<=4104:
                    self.partial.clear(); raise ValueError("XDS frame")
                if len(self.partial)<size+3: break
                reply=await self.call(1,self.partial[3:3+size])
                del self.partial[:3+size]
                self.queue(struct.pack("<BH",42,len(reply))+reply)
            return b""
        if ep==(0x82 if f=="al_link" else 0x83) and f!="cdc_uart":
            while not self.responses: self.event.clear(); await self.event.wait()
            if f=="cmsis_dap": n=min(n,64)
            reply=bytes(self.responses[:n]); del self.responses[:n]
            return reply
        if f=="cdc_uart" and ep in (1,0x84):
            if not self.uart_ready:
                await self.call(1,self.line); self.uart_ready=True
            if ep==1:
                pos=0
                while pos<n:
                    sent,=await self.call(2,data[pos:pos+128])
                    pos+=sent
                    if not sent: await asyncio.sleep(.001)
                return b""
            while not self.responses:
                self.responses.extend(await self.call(3))
                if not self.responses: await asyncio.sleep(.008)
            reply=bytes(self.responses[:n]); del self.responses[:n]; return reply
        if f=="xds110" and ep==1: return b""
        if f in ("cdc_uart","xds110") and ep in (0x81,0x84): await asyncio.Future()
        raise ValueError("Endpoint")

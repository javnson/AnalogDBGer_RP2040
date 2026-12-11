"""Regression tests for independent mappings, framed endpoints and policy rollback."""
import asyncio
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch

from children import Child
from service import Manager
from xvc import listener

class Fake:
    def __init__(self,serial): self.serial=serial; self.calls=[]
    async def call(self,ch,op,data=b""):
        self.calls.append((ch,op,bytes(data)))
        if (ch,op)==(3,1): return b"\0\0\0\0"+data
        if (ch,op)==(6,1): return data
        if (ch,op)==(6,2):
            bits=struct.unpack_from("<I",data)[0]
            return data[-((bits+7)//8):]
        return b""

class MappingTests(unittest.IsolatedAsyncioTestCase):
    def test_bad_policy_leaves_other_products_available(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            template=(Path(__file__).parent/"product.ini").read_text()
            (root/"good.ini").write_text(template)
            (root/"bad.ini").write_text(template.replace("al_link","unknown"))
            manager=Manager(root,root/"state")
            self.assertEqual(list(manager.rules),[(0x1209,1)])
            self.assertIn("bad.ini",manager.status()["errors"])
            (root/"duplicate.ini").write_text(template)
            self.assertFalse(Manager(root,root/"state").rules)

    async def test_fragmented_xds(self):
        c=Child(Fake("0011223344556677"),"xds110",5)
        await c.transfer(2,2,b"\x2a\x02")
        await c.transfer(2,3,b"\0ab")
        self.assertEqual(await c.transfer(0x83,3,b""),b"\x2a\x06\0")
        self.assertEqual(await c.transfer(0x83,8,b""),b"\0\0\0\0ab")

    async def test_xvc(self):
        p=Fake("11")
        port,stop=await listener(p,0)
        try:
            r,w=await asyncio.open_connection("127.0.0.1",port)
            w.write(b"getinfo:settck:\x10\0\0\0shift:\x09\0\0\0\0\0\xaa\x01")
            await w.drain()
            self.assertEqual(await r.readline(),b"xvcServer_v1.0:2048\n")
            self.assertEqual(await r.readexactly(6),b"\x10\0\0\0\xaa\x01")
            w.close(); await w.wait_closed()
        finally: await stop()
        self.assertEqual(p.calls[-1][:2],(6,0))

    async def test_boards_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager=Manager(Path(__file__).parent,Path(tmp))
            def board(sn):
                return dict(p=Fake(sn),enabled=[],children={},slot=manager.slot(sn))
            a,b=board("0000000000000001"),board("0000000000000002")
            with patch("service.usbip",new_callable=AsyncMock):
                await manager.apply(a,["al_link"])
                await manager.apply(b,["al_link"])
            self.assertNotEqual(a["children"]["al_link"].bus,b["children"]["al_link"].bus)
            with patch("service.usbip",side_effect=OSError("attach failed")):
                with self.assertRaises(OSError): await manager.apply(a,["cmsis_dap"])
            self.assertEqual(a["enabled"],["al_link"])
            self.assertEqual(a["p"].calls[-1],(0,2,b"\1"))
            self.assertEqual(len(manager.children),2)
            await manager.apply(a,[])
            self.assertEqual(list(manager.children.values()),[b["children"]["al_link"]])

if __name__=="__main__": unittest.main()

import asyncio
import struct

async def listener(probe,port):
    active = asyncio.Lock()
    clients=set()
    async def handle(r,w):
        task=asyncio.current_task()
        clients.add(task)
        try:
            if active.locked():
                return
            async with active:
                try:
                    while True:
                        cmd=await r.readuntil(b":")
                        if cmd==b"getinfo:":
                            reply=b"xvcServer_v1.0:2048\n"
                        elif cmd==b"settck:":
                            reply=await probe.call(6,1,await r.readexactly(4))
                        elif cmd==b"shift:":
                            head=await r.readexactly(4)
                            bits=struct.unpack("<I",head)[0]
                            if not 1<=bits<=2048:
                                break
                            data=await r.readexactly(2*((bits+7)//8))
                            reply=await probe.call(6,2,head+data)
                        else:
                            break
                        w.write(reply)
                        await w.drain()
                finally:
                    await probe.call(6,0)
        except (ValueError,OSError,asyncio.IncompleteReadError,asyncio.LimitOverrunError):
            pass
        finally:
            clients.discard(task)
            w.close()
    server=await asyncio.start_server(handle,"127.0.0.1",port,limit=32)
    async def stop():
        server.close()
        await server.wait_closed()
        tasks=list(clients)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
    return server.sockets[0].getsockname()[1],stop

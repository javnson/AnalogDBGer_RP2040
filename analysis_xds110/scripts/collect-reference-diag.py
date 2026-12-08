import subprocess as sp
import time
from pathlib import Path
from os import environ
import usb.core
import libusb_package
from datetime import datetime
out = Path(__file__).resolve().parents[1] / "local" / datetime.now().strftime("dbgjtag-%Y%m%d-%H%M%S-%f")
out.mkdir(parents=True)
serial = 'LS420APL'
bd = Path(environ['LOCALAPPDATA']) / 'Texas Instruments/CCS/ccs1281/0/0/BrdDat/testBoard.dat'
content = bd.read_text()
assert content.count('pod_serial=D3346F2A') == 1
cfg = out / 'integrity-reference.dat'
cfg.write_text(content.replace('pod_serial=D3346F2A','pod_serial='+serial))
import re
loc=sp.check_output(["pwsh","-NoProfile","-Command","(Get-PnpDeviceProperty -InstanceId 'USB\\VID_0451&PID_BEF3\\"+serial+"' -KeyName DEVPKEY_Device_LocationPaths).Data[0]"],text=True)
path=tuple(map(int,re.findall(r"USB\((\d+)\)",loc)))
physical=[(d.bus,d.address) for d in usb.core.find(find_all=True,idVendor=0x451,idProduct=0xbef3,backend=libusb_package.get_libusb1_backend()) if d.port_numbers==path]
assert len(physical)==1,physical
bus,addr=physical[0]
pcap = out / 'xds110-reference-dbgjtag.pcap'
args=['C:/Program Files/USBPcap/USBPcapCMD.exe','-d',r'\\.\USBPcap'+str(bus),'--devices',str(addr),'-o',str(pcap)]
def run_test(opt, value):
    cmd=['C:/ti/ccs1281/ccs/ccs_base/common/uscif/dbgjtag.exe','-f',str(cfg),'-rv','-o',opt,value]
    proc=sp.run(cmd,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=35)
    return proc.returncode,proc.stdout.decode(errors='replace')
with (out/'usbpcap-dbgjtag.txt').open('wb') as caplog:
    proc=sp.Popen(args,stdin=sp.PIPE,stdout=caplog,stderr=caplog)
    try:
        time.sleep(2)
        runs=[]
        for opt,val in [('-S','integrity'),('-S','pathlength'),('-S','brokenpath'),('-T','control,repeat=1,verbose=true'),('-T','memory,repeat=1,verbose=true'),('-T','observe')]:
            code,log=run_test(opt,val)
            runs.append(f'\n## {opt} {val} (exit {code})\n'+log)
            print(opt,val,code,flush=True)
        (out/'xds110-reference-dbgjtag.txt').write_text(f'Serial {serial}, USB bus {bus} address {addr}\n'+''.join(runs),encoding='utf8')
        time.sleep(.6)
    finally:
        if proc.poll() is None:
            try: proc.communicate(b'q\n',timeout=3)
            except sp.TimeoutExpired:
                proc.terminate();proc.wait(5)
print('capture',pcap.stat().st_size if pcap.exists() else 0)

"""Assemble the three distributable components on Windows x64."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

root=Path(__file__).resolve().parents[1]
work=root/"build/mapper-pack"
out=root/"release/mapped"
work.mkdir(parents=True,exist_ok=True)
out.mkdir(parents=True,exist_ok=True)

def run(*args):
    subprocess.run(args,check=True,cwd=root)

def freeze(name,entry,*extra):
    run(sys.executable,"-m","PyInstaller","--noconfirm","--clean","--distpath",work/"bin",
        "--workpath",work/"temp","--specpath",work,"--name",name,*extra,root/entry)

def copy(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(src,dst)

def main():
    run(sys.executable,root/"firmware/build.py")
    tcl_root=Path(sys.base_prefix)/"tcl"
    if (tcl_root/"tcl8.6/init.tcl").is_file():
        os.environ.setdefault("TCL_LIBRARY",str(tcl_root/"tcl8.6"))
        os.environ.setdefault("TK_LIBRARY",str(tcl_root/"tk8.6"))
    run(sys.executable,"-c","import tkinter; r=tkinter.Tk(); r.withdraw(); r.destroy()")
    freeze("ProbeMapper","production/service.py","--onedir")
    freeze("ProbePanel","professional/panel.py","--onefile","--windowed","--icon",root/"professional/probe.ico",
           "--add-data",str(root/"professional/probe.ico")+";.")
    winsw=Path(os.getenv("WINSW_EXE",root/"build/WinSW.NET461.exe"))
    if hashlib.sha256(winsw.read_bytes()).hexdigest()!="b5066b7bbdfba1293e5d15cda3caaea88fbeab35bd5b38c41c913d492aadfc4f":
        raise ValueError("Unexpected WinSW 2.12.0 .NET461 SHA-256")
    installer=Path(os.environ.get("USBIP_INSTALLER",root/"build/usbip-certified.exe"))
    if hashlib.sha256(installer.read_bytes()).hexdigest()!="51620fa5f9f8be5932bc9d786deee557ce06d5407a99cab490dcfac71f185fea":
        raise ValueError("Unexpected usbip-win2 installer SHA-256")
    ti=Path(os.getenv("TI_XDS110_DRIVERS","C:/ti/ccs1281/ccs/ccs_base/emulation/windows/xds110_drivers"))
    store=Path(os.environ["WINDIR"])/"System32/DriverStore/FileRepository"
    al=Path(os.environ["ANLOGIC_DRIVERS"]) if "ANLOGIC_DRIVERS" in os.environ else next(
        p for p in sorted(store.glob("anlocyusb.inf_*")) if (p/"anlocyusb.cat").is_file() and
        b"VID_336C&PID_1001" in (p/"anlocyusb.inf").read_bytes().replace(bytes(1),b"").upper()
    )
    for part in ("firmware","production","professional"):
        with tempfile.TemporaryDirectory(dir=work) as temp:
            pkg=Path(temp)/part
            pkg.mkdir()
            copy(root/"README.md",pkg/"README.md")
            if part=="firmware":
                for name in ("LICENSE","Apache-2.0.txt"):
                    copy(root/"firmware/debugprobe"/name,pkg/"licenses"/name)
                for name in ("professional","production"):
                    copy(root/f"build/mapped-probe/{name}.uf2",pkg/f"{name}.uf2")
            else:
                copy(root/f"{part}/product.ini",pkg/"product.ini")
                copy(root/"production/install.bat",pkg/"install.bat")
                copy(winsw,pkg/"ProbeService.exe")
                copy(root/"production/ProbeService.xml",pkg/"ProbeService.xml")
                copy(root/"production/WinSW-LICENSE.txt",pkg/"WinSW-LICENSE.txt")
                shutil.copytree(work/"bin/ProbeMapper",pkg/"engine")
                dep=pkg/"dependencies"
                copy(installer,dep/"usbip-certified.exe")
                for name in ("anlocyusb.inf","anlocyusb.sys","anlocyusb.cat"): copy(al/name,dep/"anlogic"/name)
                for name in ("xds110_debug.inf","xds110_debug.cat"): copy(ti/name,dep/"ti"/name)
                for arch in ("x64","i386"): shutil.copytree(ti/arch,dep/"ti"/arch)
                copy(root/"production/TESTING.md",pkg/"TESTING.md")
                if part=="professional": copy(work/"bin/ProbePanel.exe",pkg/"ProbePanel.exe")
            manifest="".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(pkg).as_posix()}\n"
                             for p in sorted(pkg.rglob("*")) if p.is_file())
            (pkg/"SHA256SUMS.txt").write_text(manifest,encoding="utf-8")
            archive=Path(temp)/f"{part}.zip"
            with zipfile.ZipFile(archive,"w",zipfile.ZIP_DEFLATED,compresslevel=3) as z:
                for p in pkg.rglob("*"):
                    if p.is_file(): z.write(p,p.relative_to(pkg))
            archive.replace(out/f"{part}.zip")
    print(out)

if __name__=="__main__": main()

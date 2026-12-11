"""AnalogDBGer professional desktop application."""
import base64
import json
import socket
import threading
import queue
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
import sys

SECTIONS={
    "MCU 调试":[("cmsis_dap","CMSIS-DAP","STM32 / ARM SWD"),("xds110","XDS110","TI C2000 JTAG")],
    "FPGA 调试与配置":[("al_link","AL-Link","Anlogic EG4S JTAG"),("ice40","iCE40 配置","UP5K · SPI SRAM"),
                     ("xilinx_xvc","Xilinx Virtual Cable","Vivado · JTAG")],
    "串口":[("cdc_uart","USB UART","目标板 TX / RX")]}

def request(op,**fields):
    payload=json.dumps(dict(op=op,**fields)).encode()+b"\n"
    with socket.create_connection(("127.0.0.1",47631),2) as s:
        s.settimeout(100)
        s.sendall(payload)
        with s.makefile("rb") as fp:
            data=json.loads(fp.readline(200000))
    if "error" in data: raise ValueError(data["error"])
    return data["ok"]

class Panel:
    def __init__(self,root):
        self.root=root
        root.title("AnalogDBGer  ·  专业驱动")
        root.minsize(760,510)
        icon=Path(getattr(sys,"_MEIPASS",Path(__file__).parent))/"probe.ico"
        if icon.exists(): root.iconbitmap(str(icon))
        style=ttk.Style()
        if "vista" in style.theme_names(): style.theme_use("vista")
        style.configure("Title.TLabel",font=("Segoe UI",19,"bold"))
        style.configure("Muted.TLabel",foreground="#526678")
        shell=ttk.Frame(root,padding=20); shell.pack(fill="both",expand=True)
        ttk.Label(shell,text="Pico 调试器",style="Title.TLabel").pack(anchor="w")
        group=ttk.LabelFrame(shell,text="已连接设备",padding=10); group.pack(fill="x",pady=(10,8))
        self.selector=ttk.Combobox(group,state="readonly",width=43)
        self.selector.pack(side="left",fill="x",expand=True)
        self.selector.bind("<<ComboboxSelected>>",lambda e:self.select())
        self.mode=ttk.Label(group,style="Muted.TLabel"); self.mode.pack(side="left",padx=10)
        ttk.Button(group,text="刷新",command=self.refresh).pack(side="right")
        body=ttk.Frame(shell); body.pack(fill="both",expand=True)
        self.vars={}; self.buttons={}
        for col,(title,items) in enumerate(SECTIONS.items()):
            body.columnconfigure(col,weight=1,uniform="feature")
            box=ttk.LabelFrame(body,text=title,padding=10)
            box.grid(column=col,row=0,padx=(0,6),sticky="nsew")
            for name,label,hint in items:
                self.vars[name]=v=tk.BooleanVar()
                self.buttons[name]=c=ttk.Checkbutton(box,text=label,variable=v,command=self.edited)
                c.pack(anchor="w",pady=(8,0))
                ttk.Label(box,text=hint,style="Muted.TLabel").pack(anchor="w",padx=17,pady=(0,7))
        tools=ttk.LabelFrame(shell,text="当前映射",padding=10); tools.pack(fill="x",pady=8)
        self.mapping=ttk.Label(tools,wraplength=520); self.mapping.pack(side="left")
        self.program=ttk.Button(tools,text="载入 SRAM…",command=self.flash); self.program.pack(side="right")
        self.nor=ttk.Button(tools,text="写入 SPI Flash…",command=lambda:self.flash(True)); self.nor.pack(side="right",padx=4)
        foot=ttk.Frame(shell); foot.pack(fill="x",pady=(8,0))
        self.feedback=ttk.Label(foot,text="正在连接服务",style="Muted.TLabel",wraplength=530); self.feedback.pack(side="left")
        self.apply=ttk.Button(foot,text="应用到此设备",command=self.commit); self.apply.pack(side="right")
        ttk.Button(foot,text="还原选择",command=lambda:self.select(True)).pack(side="right",padx=6)
        self.boards={}; self.serial=None; self.dirty=False; self.busy=False; self.reading=False
        self.events=queue.SimpleQueue()
        self.select(True); self.refresh(); self.poll()

    def job(self,fn,cb):
        def work():
            try: item=(cb,fn(),None)
            except Exception as ex: item=(cb,None,str(ex))
            self.events.put(item)
        threading.Thread(target=work,daemon=True).start()

    def poll(self):
        while not self.events.empty():
            cb,value,error=self.events.get(); cb(value,error)
        self.root.after(80,self.poll)

    def refresh(self):
        if self.reading or self.busy: return
        self.reading=True
        self.job(lambda:request("status"),self.updated)

    def updated(self,result,error):
        self.reading=False
        if error:
            self.boards={}
            self.feedback.config(text="无法连接映射服务。请检查 AnalogDBGer 服务状态。")
        else:
            self.boards={b["serial"]:b for b in result["boards"]}
            if result["errors"]: self.feedback.config(text="  ".join(result["errors"].values()))
            elif not self.boards: self.feedback.config(text="等待 Pico 接入")
            elif self.feedback.cget("text") in ("正在连接服务","等待 Pico 接入","无法连接映射服务。请检查 AnalogDBGer 服务状态。"):
                self.feedback.config(text="服务已连接")
        keys=list(self.boards)
        self.selector["values"]=[f"{self.boards[k]['name']}   ·   {k}" for k in keys]
        if keys: self.selector.current(keys.index(self.serial) if self.serial in keys else 0)
        else: self.selector.set("")
        self.select()
        if hasattr(self,"timer"): self.root.after_cancel(self.timer)
        self.timer=self.root.after(2400,self.refresh)

    def select(self,force=False):
        idx=self.selector.current()
        s=list(self.boards)[idx] if 0<=idx<len(self.boards) else None
        b=self.boards.get(s,{})
        if force or s!=self.serial: self.dirty=False
        if not self.dirty:
            for k,v in self.vars.items(): v.set(k in b.get("enabled",[]))
        self.serial=s
        editable=b.get("mode")=="professional" and not self.busy
        for c in self.buttons.values(): c.state(["!disabled" if editable else "disabled"])
        self.apply.state(["!disabled" if editable and self.dirty else "disabled"])
        enabled=b.get("enabled",[])
        self.program.state(["!disabled" if "ice40" in enabled and not self.busy else "disabled"])
        self.nor.state(["!disabled" if "ice40" in enabled and not self.busy else "disabled"])
        self.mode.config(text={"professional":"专业版","production":"量产版 · 只读"}.get(b.get("mode"),""))
        names=b.get("mapped",[]) + (["iCE40 SRAM"] if "ice40" in enabled else [])
        if b.get("xvc"): names.append(f"XVC 127.0.0.1:{b['xvc']}")
        self.mapping.config(text="   ·   ".join(names) or "尚无映射")

    def edited(self):
        self.dirty=True
        self.select()

    def submit(self,fn,success):
        self.busy=True; self.select(); self.selector.state(["disabled"])
        self.feedback.config(text="正在处理…")
        def done(_,error):
            self.busy=False; self.selector.configure(state="readonly")
            self.feedback.config(text=error or success)
            if not error: self.dirty=False
            self.select(); self.refresh()
        self.job(fn,done)

    def commit(self):
        s=self.serial; names=[k for k,v in self.vars.items() if v.get()]
        removed=set(self.boards[s]["enabled"])-set(names)
        if removed and not messagebox.askyesno("关闭映射","关闭以下映射将中断对应连接。\n"+", ".join(sorted(removed))): return
        self.submit(lambda:request("apply",serial=s,enabled=names),"设备配置已保存")

    def flash(self,nor=False):
        path=filedialog.askopenfilename(filetypes=[("iCE40 binary","*.bin")])
        if not path: return
        s=self.serial
        prompt=(f"将从地址 0 擦写并校验 W25Q32JV。请确认使用 Flash 接线，GP10 连接 DO。\n{s} · {Path(path).name}" if nor else f"向 {s} 加载 {Path(path).name}？")
        if not messagebox.askyesno("写入 SPI Flash" if nor else "配置 SRAM",prompt): return
        def upload():
            p=Path(path)
            if not 0<p.stat().st_size<=131072: raise ValueError("位流必须在 128 KiB 以内")
            return request("ice40_nor" if nor else "ice40",serial=s,data=base64.b64encode(p.read_bytes()).decode())
        self.submit(upload,"Flash 读回校验通过" if nor else "CDONE 已确认，配置完成")

if __name__=="__main__":
    window=tk.Tk()
    Panel(window)
    window.mainloop()

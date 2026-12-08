"""Windows desktop configurator for the RP2040 probe."""
import json
import os
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from build import ROOT, build
from config import HEADER, LEDS, NAMES, ROUTING, SIGNALS, choices, sync_pair, validate

DEFAULT = Path(__file__).with_name("pico-default.json")
OFF = "关闭"


class Editor:
    def __init__(self, root):
        self.root = root
        root.title("AnalogDBGer · Pico 量产配置")
        self.busy = False
        self.results = Queue()
        self.pins, self.leds, self.enabled, self.controls = {}, {}, {}, {}
        self.menus = {}
        self.routing = tk.StringVar()
        self.first = tk.StringVar(value="TX")
        self.usb_id = tk.StringVar()
        self.problem = tk.StringVar()
        self.reserved = tk.StringVar()
        self.status = tk.StringVar()
        self.output = ROOT / "release/factory"
        self.last = None
        panel = ttk.Frame(root, padding=16)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Raspberry Pi Pico  /  RP2040", font=("Segoe UI", 15, "bold")).pack(anchor="w")
        ttk.Label(panel, text="编号使用 GP。指示灯可选关闭、有效电平及 GPIO；GP25 为板载灯。").pack(anchor="w", pady=(2, 8))
        grid = ttk.Frame(panel)
        grid.pack(fill="x")
        for col, title in enumerate(("启用功能", "信号 GPIO", "活动指示灯 GPIO / 电平")):
            ttk.Label(grid, text=title).grid(row=0, column=col, sticky="w", padx=5)
        for row, (k, signals) in enumerate(SIGNALS.items(), 1):
            self.enabled[k] = tk.BooleanVar()
            self.controls[k] = []
            ttk.Checkbutton(grid, text=NAMES[k], variable=self.enabled[k],
                            command=self.refresh).grid(row=row, column=0, sticky="nw", padx=5, pady=7)
            io = ttk.Frame(grid)
            io.grid(row=row, column=1, sticky="nw", padx=5, pady=5)
            for j, signal in enumerate(signals):
                v = self.pins[k, signal] = tk.StringVar()
                ttk.Label(io, text=signal.upper()).grid(row=j//2, column=2*(j%2), sticky="w")
                self.pin_menu(k, signal, False, io, v, j//2, 2*(j%2)+1)
            lights = ttk.Frame(grid)
            lights.grid(row=row, column=2, sticky="nw", padx=5, pady=5)
            for j, led in enumerate(LEDS[k]):
                v, level = tk.StringVar(), tk.StringVar()
                self.leds[k, led] = (v, level)
                ttk.Label(lights, text=led.upper()).grid(row=j, column=0, sticky="w")
                self.pin_menu(k, led, True, lights, v, j, 1)
                self.combo(k, lights, level, ["高有效", "低有效"], j, 2)
        route = ttk.Frame(panel)
        route.pack(fill="x", pady=3)
        ttk.Label(route, text="CDC 引脚模式").pack(side="left")
        self.mode_widget = ttk.Combobox(route, state="readonly", width=35, textvariable=self.routing,
                                        values=list(ROUTING.values()))
        self.mode_widget.pack(side="left", padx=7)
        self.mode_widget.bind("<<ComboboxSelected>>", lambda _: self.refresh(pair=True))
        ttk.Label(route, text="先选").pack(side="left", padx=(8, 2))
        self.first_widget = ttk.Combobox(route, state="readonly", width=4, textvariable=self.first, values=("TX", "RX"))
        self.first_widget.pack(side="left")
        self.first_widget.bind("<<ComboboxSelected>>", lambda _: self.refresh(pair=True))
        opts = ttk.Frame(panel)
        opts.pack(fill="x", pady=(8, 5))
        ttk.Label(opts, text="保留 GPIO（逗号分隔）").pack(side="left")
        ttk.Entry(opts, textvariable=self.reserved, width=25).pack(side="left", padx=6)
        ttk.Label(opts, text="通用 VID:PID").pack(side="left", padx=(8, 2))
        self.id_entry = ttk.Entry(opts, textvariable=self.usb_id, width=12)
        self.id_entry.pack(side="left")
        ttk.Label(panel, text="后续扩展：iCE40UP5K-SG48I、Xilinx FPGA").pack(anchor="w", pady=(0, 8))
        ttk.Separator(panel).pack(fill="x")
        buttons = ttk.Frame(panel)
        buttons.pack(fill="x", pady=10)
        ttk.Button(buttons, text="打开配置", command=self.load).pack(side="left")
        ttk.Button(buttons, text="保存配置", command=self.save).pack(side="left", padx=4)
        self.open_button = ttk.Button(buttons, text="打开产物目录", state="disabled",
                                      command=lambda: os.startfile(self.last))
        self.open_button.pack(side="right")
        self.build_button = ttk.Button(buttons, text="编译固件和驱动", command=self.start)
        self.build_button.pack(side="right", padx=5)
        ttk.Label(panel, textvariable=self.status, wraplength=650).pack(anchor="w")
        ttk.Label(panel, textvariable=self.problem, foreground="#9d351b").pack(anchor="w")
        self.apply(json.loads(DEFAULT.read_text(encoding="utf-8")))
        self.usb_id.trace_add("write", lambda *_: self.refresh())
        self.reserved.trace_add("write", lambda *_: self.refresh())
        self.status.set("已载入官方 Pico 接线预设。")

    def combo(self, k, parent, var, values, row, col):
        widget = ttk.Combobox(parent, textvariable=var, values=values, width=7, state="readonly")
        widget.grid(row=row, column=col, padx=(2, 8), pady=1)
        self.controls[k].append(widget)

    def pin_menu(self, key, signal, led, parent, var, row, col):
        widget = ttk.Menubutton(parent, width=6, textvariable=var)
        menu = tk.Menu(widget, tearoff=False)
        values = ([None] if led else []) + sorted(set(HEADER) | ({25} if led else set()))
        for i, pin in enumerate(values):
            label = OFF if pin is None else f"GP{pin}  ·  {HEADER.get(pin, '板载')}"
            menu.add_radiobutton(label=label, value=OFF if pin is None else str(pin), variable=var,
                                 columnbreak=i > 0 and i % 10 == 0,
                                 command=lambda: self.refresh(pair=(key == "cdc" and not led)))
        widget.configure(menu=menu)
        widget.grid(row=row, column=col, padx=(2, 7), pady=1)
        self.menus[key, signal, led] = (widget, menu, values)

    def refresh(self, pair=False):
        for k, widgets in self.controls.items():
            for widget in widgets:
                widget.configure(state="readonly" if self.enabled[k].get() else "disabled")
        self.id_entry.configure(state="disabled" if self.enabled["al"].get() or self.enabled["xds"].get() else "normal")
        self.mode_widget.configure(state="readonly" if self.enabled["cdc"].get() else "disabled")
        linked = self.enabled["cdc"].get() and self.routing.get() != ROUTING["auto"]
        self.first_widget.configure(state="readonly" if linked else "disabled")
        try:
            c = self.collect(check=False)
            if pair:
                sync_pair(c, self.first.get().lower())
                for signal, value in c["features"]["cdc"]["pins"].items():
                    self.pins["cdc", signal].set(value)
            for (k, s, led), (widget, menu, values) in self.menus.items():
                widget.configure(state="normal" if self.enabled[k].get() else "disabled")
                available = choices(c, k, s, led, self.first.get().lower())
                for i, pin in enumerate(values):
                    menu.entryconfigure(i, state="normal" if pin is None or pin in available else "disabled")
            validate(c)
            self.problem.set("")
            self.build_button.configure(state="disabled" if self.busy else "normal")
        except ValueError as exc:
            self.problem.set(str(exc))
            self.build_button.configure(state="disabled")

    def apply(self, c):
        validate(c)
        for k, f in c["features"].items():
            self.enabled[k].set(f["enabled"])
            for sig, pin in f["pins"].items():
                self.pins[k, sig].set(pin)
            for led, cfg in f["leds"].items():
                v, level = self.leds[k, led]
                v.set(OFF if cfg["pin"] is None else cfg["pin"])
                level.set("低有效" if cfg["active_low"] else "高有效")
        self.routing.set(ROUTING[c.get("uart_routing", "auto")])
        self.usb_id.set(c.get("class_usb_id") or "")
        self.reserved.set(",".join(map(str, c["reserved"])))
        self.refresh()

    def collect(self, check=True):
        reserved = self.reserved.get().strip().replace("，", ",")
        c = dict(version=1, reserved=[int(x.strip()) for x in reserved.split(",")] if reserved else [], features={})
        if self.usb_id.get().strip():
            c["class_usb_id"] = self.usb_id.get().strip().upper()
        c["uart_routing"] = next(k for k, text in ROUTING.items() if text == self.routing.get())
        for k, signals in SIGNALS.items():
            leds = {}
            for led in LEDS[k]:
                v, level = self.leds[k, led]
                leds[led] = dict(pin=None if v.get() == OFF else int(v.get()), active_low=level.get() == "低有效")
            c["features"][k] = dict(enabled=self.enabled[k].get(),
                                    pins={sig: int(self.pins[k, sig].get()) for sig in signals}, leds=leds)
        if check:
            validate(c)
        return c

    def load(self):
        name = filedialog.askopenfilename(filetypes=[("配置", "*.json")])
        if name:
            try:
                self.apply(json.loads(Path(name).read_text(encoding="utf-8-sig")))
                self.status.set(f"已载入 {name}")
            except (ValueError, OSError) as exc:
                messagebox.showerror("配置错误", str(exc))

    def save(self):
        try:
            c = self.collect()
            name = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("配置", "*.json")])
            if name:
                Path(name).write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
                self.status.set(f"已保存 {name}")
        except (ValueError, OSError) as exc:
            messagebox.showerror("无法保存配置", str(exc))

    def start(self):
        if self.busy:
            return
        try:
            c = self.collect()
        except ValueError as exc:
            messagebox.showerror("请检查 GPIO 分配", str(exc))
            return
        self.busy = True
        self.build_button.configure(state="disabled")
        self.status.set("正在编译并检查固件、生成驱动目录文件……")

        def worker():
            try:
                self.results.put((True, build(c, self.output)))
            except Exception as exc:
                self.results.put((False, str(exc)))
        Thread(target=worker).start()
        self.root.after(200, self.poll)

    def poll(self):
        try:
            ok, value = self.results.get_nowait()
        except Empty:
            self.root.after(200, self.poll)
            return
        self.busy = False
        self.refresh()
        if ok:
            self.last = value
            self.open_button.configure(state="normal")
            self.status.set(f"已生成 {value}")
        else:
            self.status.set("本次构建失败。")
            messagebox.showerror("构建失败", value)


if __name__ == "__main__":
    root = tk.Tk()
    Editor(root)
    root.mainloop()


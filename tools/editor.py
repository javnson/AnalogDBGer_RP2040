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
        panel = ttk.Frame(root, padding=(14, 10))
        panel.pack(fill="both", expand=True)
        panel.columnconfigure((0, 1), weight=1, uniform="features")
        ttk.Label(panel, text="Raspberry Pi Pico  /  RP2040", font=("Segoe UI", 15, "bold")).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
        for index, key in enumerate(SIGNALS):
            group = ttk.LabelFrame(panel, text=NAMES[key], padding=(10, 6))
            group.grid(row=1 + index // 2, column=index % 2, sticky="nsew", padx=3, pady=4)
            self.feature_controls(group, key)

        opts = ttk.LabelFrame(panel, text="板级设置", padding=(10, 6))
        opts.grid(row=3, column=0, columnspan=2, sticky="ew", padx=3, pady=4)
        ttk.Label(opts, text="保留 GPIO（逗号分隔）").grid(row=0, column=0, sticky="w")
        ttk.Entry(opts, textvariable=self.reserved, width=22).grid(row=0, column=1, padx=(4, 15))
        ttk.Label(opts, text="通用 VID:PID").grid(row=0, column=2, sticky="w")
        self.id_entry = ttk.Entry(opts, textvariable=self.usb_id, width=12)
        self.id_entry.grid(row=0, column=3, padx=4)
        ttk.Label(opts, text="引脚编号使用 GP，GP25 为板载指示灯。").grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(4, 0))

        actions = ttk.LabelFrame(panel, text="配置与构建", padding=(10, 6))
        actions.grid(row=4, column=0, columnspan=2, sticky="ew", padx=3, pady=4)
        buttons = ttk.Frame(actions)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="打开配置", command=self.load).pack(side="left")
        ttk.Button(buttons, text="保存配置", command=self.save).pack(side="left", padx=4)
        self.open_button = ttk.Button(buttons, text="打开产物目录", state="disabled",
                                      command=lambda: os.startfile(self.last))
        self.open_button.pack(side="right")
        self.build_button = ttk.Button(buttons, text="编译固件和驱动", command=self.start)
        self.build_button.pack(side="right", padx=5)
        ttk.Label(actions, textvariable=self.status, wraplength=620).pack(anchor="w", pady=(5, 0))
        ttk.Label(actions, textvariable=self.problem, foreground="#9d351b", wraplength=620).pack(anchor="w")
        self.apply(json.loads(DEFAULT.read_text(encoding="utf-8")))
        self.usb_id.trace_add("write", lambda *_: self.refresh())
        self.reserved.trace_add("write", lambda *_: self.refresh())
        self.status.set("已载入官方 Pico 接线预设。")

    def feature_controls(self, group, key):
        self.enabled[key] = tk.BooleanVar()
        self.controls[key] = []
        ttk.Checkbutton(group, text="启用", variable=self.enabled[key], command=self.refresh).grid(
            row=0, column=0, sticky="w")
        ttk.Label(group, text="信号 GPIO").grid(row=0, column=1, sticky="w", padx=4)
        io = ttk.Frame(group)
        io.grid(row=1, column=0, columnspan=2, sticky="w")
        for i, signal in enumerate(SIGNALS[key]):
            row, col = divmod(i, 2)
            var = self.pins[key, signal] = tk.StringVar()
            ttk.Label(io, text=signal.upper(), width=6).grid(row=row, column=2*col, sticky="w")
            self.pin_menu(key, signal, False, io, var, row, 2*col + 1)

        ttk.Separator(group).grid(row=2, column=0, columnspan=2, sticky="ew", pady=5)
        lights = ttk.Frame(group)
        lights.grid(row=3, column=0, columnspan=2, sticky="w")
        for row, led in enumerate(LEDS[key]):
            pin, level = self.leds[key, led] = (tk.StringVar(), tk.StringVar())
            ttk.Label(lights, text=f"{led.upper()} 灯", width=9).grid(row=row, column=0, sticky="w")
            self.pin_menu(key, led, True, lights, pin, row, 1)
            self.combo(key, lights, level, ["高有效", "低有效"], row, 2)
        if key == "cdc":
            route = ttk.Frame(group)
            route.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
            ttk.Label(route, text="引脚模式").grid(row=0, column=0, sticky="w")
            self.mode_widget = ttk.Combobox(route, state="readonly", width=26, textvariable=self.routing,
                                            values=list(ROUTING.values()))
            self.mode_widget.grid(row=0, column=1, padx=4)
            self.mode_widget.bind("<<ComboboxSelected>>", lambda _: self.refresh(pair=True))
            ttk.Label(route, text="先选").grid(row=1, column=0, sticky="w")
            self.first_widget = ttk.Combobox(route, state="readonly", width=4, textvariable=self.first,
                                             values=("TX", "RX"))
            self.first_widget.grid(row=1, column=1, sticky="w", padx=4, pady=2)
            self.first_widget.bind("<<ComboboxSelected>>", lambda _: self.refresh(pair=True))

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


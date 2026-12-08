"""Exercise real Tk menu actions without flashing hardware or displaying a window."""
import tkinter as tk
from editor import Editor, OFF
from config import ROUTING

root = tk.Tk()
root.withdraw()
try:
    e = Editor(root)
    for k in ("al", "dap", "xds"):
        e.enabled[k].set(False)
    e.leds["cdc", "tx"][0].set(OFF)
    e.leds["cdc", "rx"][0].set(OFF)
    e.reserved.set("6,7,8,9")
    e.routing.set(ROUTING["adjacent"])
    e.refresh(pair=True)

    def item(k, s, val, led=False):
        _, menu, vals = e.menus[k, s, led]
        return menu, vals.index(val)

    def state(k, s, val, led=False):
        menu, i = item(k, s, val, led)
        return menu.entrycget(i, "state")

    def select(k, s, val, led=False):
        menu, i = item(k, s, val, led)
        menu.invoke(i)

    assert state("cdc", "tx", 8) == "disabled"
    assert state("cdc", "tx", 3) == "disabled"
    select("cdc", "tx", 4)
    assert e.collect()["features"]["cdc"]["pins"] == dict(tx=4, rx=5)
    assert [p for p in e.menus["cdc","rx",False][2] if state("cdc","rx",p) == "normal"] == [5]
    assert state("cdc", "tx", 5, True) == "disabled"
    select("cdc", "rx", 13)
    assert e.pins["cdc", "rx"].get() == "5"
    select("cdc", "tx", 21, True)
    assert state("cdc", "tx", 20) == "disabled"  # GP21 required as partner
    e.first.set("RX")
    e.refresh(pair=True)
    select("cdc", "rx", 13)
    assert e.collect()["features"]["cdc"]["pins"] == dict(tx=12, rx=13)
    assert [p for p in e.menus["cdc","tx",False][2] if state("cdc","tx",p) == "normal"] == [12]
    e.first.set("TX")
    e.routing.set(ROUTING["hardware"])
    e.refresh(pair=True)
    select("cdc","tx",12)
    assert state("cdc","rx",1) == "normal" and state("cdc","rx",5) == "disabled"
    e.routing.set(ROUTING["auto"])
    e.refresh(pair=True)
    select("cdc","tx",2)
    select("cdc","rx",18)
    assert e.collect()["features"]["cdc"]["pins"] == dict(tx=2, rx=18)
    e.enabled["al"].set(True)
    e.refresh()
    assert e.build_button.instate(["disabled"])  # collision after re-enabling a saved group
    select("cdc","rx",1)
    assert not e.build_button.instate(["disabled"])
    assert state("cdc","rx",18) == "disabled"
    print("PASS real Tk menus: exclusions, forced partner, pair reservation, modes, live conflict recovery")
finally:
    root.destroy()


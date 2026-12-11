"""Validate the board layout before compiling either identity."""
import configparser
from pathlib import Path
import sys

def generate(source,destination):
    cfg=configparser.ConfigParser()
    cfg.optionxform=str
    cfg.read(source)
    expected="AL_TDI AL_TDO AL_TCK AL_TMS XDS_TCK XDS_TMS XDS_TDI XDS_TDO DAP_SWCLK DAP_SWDIO CDC_TX CDC_RX ICE_CLK ICE_SI ICE_SS ICE_RESET ICE_DONE XL_CLK XL_MS XL_DI XL_DO".split()
    lights="AL_BUSY DAP_BUSY XDS_BUSY UART_TX_LED UART_RX_LED".split()
    if set(cfg["signals"])!=set(expected) or set(cfg["leds"])!=set(lights):
        raise ValueError("Unexpected or missing signal/LED in board configuration")
    defs={}
    used={}
    pins=set(range(23))|{26,27,28}
    for section in ("signals","leds"):
        for k,v in cfg[section].items():
            pin=int(v)
            if section=="leds" and pin==-1: defs[k]=pin; continue
            if pin not in pins and not (section=="leds" and pin==25): raise ValueError(f"{k}: GP{pin} unavailable")
            if pin in used: raise ValueError(f"GP{pin} shared by {used[pin]} and {k}")
            defs[k]=pin; used[pin]=k
    tx,rx=defs["CDC_TX"],defs["CDC_RX"]
    defs["CDC_UART_INDEX"]=next((i for i,(a,b) in enumerate([
        ((0,12,16,28),(1,13,17)),((4,8,20),(5,9,21))]) if tx in a and rx in b),-1)
    Path(destination).write_text("#pragma once\n"+"".join(f"#define {k} {v}\n" for k,v in defs.items()))
if __name__=="__main__": generate(*sys.argv[1:])

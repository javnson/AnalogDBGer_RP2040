"""Windows pyOCD entry point for the Pico's CMSIS-DAP bulk pipes on CyUSB."""
import ctypes as ct
from pathlib import Path

from pyocd.__main__ import main
from pyocd.probe.aggregator import PROBE_CLASSES
from pyocd.probe.cmsis_dap_probe import CMSISDAPProbe
from pyocd.probe.pydapaccess import DAPAccess
from pyocd.probe.pydapaccess.interface.interface import Interface

dll = ct.CDLL(str(Path(__file__).with_name("dual_dap.dll")))
dll.dap_open.argtypes = []
dll.dap_open.restype = ct.c_void_p
dll.dap_close.argtypes = [ct.c_void_p]
dll.dap_close.restype = None
dll.dap_exchange.argtypes = [ct.c_void_p, ct.c_char_p, ct.c_int, ct.POINTER(ct.c_uint8)]
dll.dap_exchange.restype = ct.c_int

class CyUSBInterface(Interface):
    is_bulk = True

    def __init__(self):
        super().__init__()
        self.vid, self.pid = 0x336c, 0x1001
        self.vendor_name = "RP2040"
        self.product_name = "Pico AL-Link + CMSIS-DAP"
        self.handle = None
        self.pending = None

    def exchange(self, packet):
        reply = (ct.c_uint8 * 64)()
        n = dll.dap_exchange(self.handle, bytes(packet), len(packet), reply)
        if n < 1 or reply[0] != packet[0]:
            raise DAPAccess.DeviceError("CMSIS-DAP transfer failed on the Pico bulk endpoints")
        return bytes(reply[:n])

    def info_string(self, selector):
        reply = self.exchange([0, selector])
        return reply[2:2 + reply[1]].rstrip(b"\x00").decode("ascii")

    def open(self):
        if self.handle:
            return
        self.handle = dll.dap_open()
        if not self.handle:
            raise DAPAccess.DeviceError("Pico disconnected or its SWD channel is busy")
        try:
            if self.info_string(2) != self.product_name:
                raise DAPAccess.DeviceError("The selected AL-Link has different firmware")
            self.serial_number = self.info_string(3)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.handle:
            dll.dap_close(self.handle)
            self.handle = None
        self.pending = None

    def write(self, data):
        if self.pending is not None:
            raise DAPAccess.DeviceError("Previous DAP packet has not been consumed")
        self.pending = self.exchange(data)

    def read(self):
        if self.pending is None:
            raise DAPAccess.DeviceError("No DAP response pending")
        reply, self.pending = self.pending, None
        return bytearray(reply)

class PicoDualProbe(CMSISDAPProbe):
    @classmethod
    def get_all_connected_probes(cls, unique_id=None, is_explicit=False):
        iface = CyUSBInterface()
        try:
            iface.open()
        except DAPAccess.Error:
            return []
        finally:
            iface.close()
        if unique_id and unique_id.lower() not in iface.serial_number.lower():
            return []
        return [cls(DAPAccess(iface.serial_number, iface))]

    @classmethod
    def get_probe_with_id(cls, unique_id, is_explicit=False):
        matches = cls.get_all_connected_probes(unique_id, is_explicit)
        return matches[0] if matches else None

if __name__ == "__main__":
    PROBE_CLASSES["picodual"] = PicoDualProbe
    main()


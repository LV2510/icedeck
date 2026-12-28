"""Wi-Fi signal, band and receive rate from the Native Wifi API, with a netsh fallback."""

import ctypes
import logging
import re
import subprocess
import time
from ctypes import wintypes

from . import env

log = logging.getLogger(__name__)
POLL_SECONDS = 2.0

_CONNECTED = 1
_OP_CURRENT_CONNECTION = 7
_OP_CHANNEL_NUMBER = 8


class _InterfaceInfo(ctypes.Structure):
    _fields_ = [("guid", wintypes.DWORD * 4), ("description", ctypes.c_wchar * 256), ("state", wintypes.DWORD)]


class _Ssid(ctypes.Structure):
    _fields_ = [("length", wintypes.ULONG), ("value", ctypes.c_ubyte * 32)]


class _Connection(ctypes.Structure):
    """WLAN_CONNECTION_ATTRIBUTES, with the association attributes inlined."""

    _fields_ = [
        ("state", wintypes.DWORD), ("mode", wintypes.DWORD), ("profile", ctypes.c_wchar * 256),
        ("ssid", _Ssid), ("bssType", wintypes.DWORD), ("bssid", ctypes.c_ubyte * 6),
        ("phyType", wintypes.DWORD), ("phyIndex", wintypes.ULONG), ("signal", wintypes.ULONG),
        ("rxRate", wintypes.ULONG), ("txRate", wintypes.ULONG), ("security", wintypes.DWORD * 4),
    ]


class _BssEntry(ctypes.Structure):
    _fields_ = [
        ("ssid", _Ssid), ("phyId", wintypes.ULONG), ("bssid", ctypes.c_ubyte * 6),
        ("bssType", wintypes.DWORD), ("phyType", wintypes.DWORD), ("rssi", wintypes.LONG),
        ("quality", wintypes.ULONG), ("inRegDomain", ctypes.c_ubyte), ("beaconPeriod", wintypes.USHORT),
        ("timestamp", ctypes.c_ulonglong), ("hostTimestamp", ctypes.c_ulonglong),
        ("capability", wintypes.USHORT), ("frequencyKhz", wintypes.ULONG),
        ("rateLength", wintypes.ULONG), ("rates", wintypes.USHORT * 126),
        ("ieOffset", wintypes.ULONG), ("ieSize", wintypes.ULONG),
    ]


def band_from_khz(khz: int) -> str | None:
    mhz = khz / 1000
    if 2400 <= mhz < 2500:
        return "2.4 GHz"
    if 4900 <= mhz < 5925:
        return "5 GHz"
    if 5925 <= mhz < 7200:
        return "6 GHz"
    return None


def band_from_channel(channel: int) -> str | None:
    """Only a hint: 6 GHz reuses channel numbers, so it is never guessed here."""
    if 1 <= channel <= 14:
        return "2.4 GHz"
    return "5 GHz" if 32 <= channel <= 177 else None


def parse_netsh(text: str) -> dict:
    """Read `netsh wlan show interfaces` by units, not by its (translated) labels."""
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        signal = re.search(r":\s*(\d{1,3})\s*%", block)
        if not signal:
            continue
        rate = re.search(r"\(M[^)\n]*\)[^:\n]*:\s*([\d.,]+)", block)
        band = re.search(r":\s*(2[.,]4|5|6)\s*GHz", block)
        return {
            "connected": True,
            "signal": min(100, int(signal[1])),
            "band": f"{band[1].replace(',', '.')} GHz" if band else None,
            "rate": round(float(rate[1].replace(",", "."))) if rate else 0,
        }
    return {"connected": False}


class _Native:
    """One WLAN client handle. Raises OSError when the API refuses a call."""

    def __init__(self):
        self.api = ctypes.WinDLL("wlanapi")
        ptr = ctypes.c_void_p
        self.api.WlanOpenHandle.argtypes = [wintypes.DWORD, ptr, ptr, ptr]
        self.api.WlanCloseHandle.argtypes = [wintypes.HANDLE, ptr]
        self.api.WlanEnumInterfaces.argtypes = [wintypes.HANDLE, ptr, ptr]
        self.api.WlanQueryInterface.argtypes = [wintypes.HANDLE, ptr, wintypes.DWORD, ptr, ptr, ptr, ptr]
        self.api.WlanGetNetworkBssList.argtypes = [
            wintypes.HANDLE, ptr, ptr, wintypes.DWORD, wintypes.BOOL, ptr, ptr,
        ]
        self.api.WlanFreeMemory.argtypes = [ptr]
        self.api.WlanFreeMemory.restype = None
        self.handle = wintypes.HANDLE()
        version = wintypes.DWORD()
        self._check(self.api.WlanOpenHandle(2, None, ctypes.byref(version), ctypes.byref(self.handle)))
        self._bands: dict[bytes, str] = {}

    @staticmethod
    def _check(code: int) -> None:
        if code:
            raise OSError(code, ctypes.FormatError(code))

    def close(self) -> None:
        self.api.WlanCloseHandle(self.handle, None)

    def interfaces(self) -> list[tuple[ctypes.Array, int]]:
        data = ctypes.c_void_p()
        self._check(self.api.WlanEnumInterfaces(self.handle, None, ctypes.byref(data)))
        try:
            count = wintypes.DWORD.from_address(data.value).value
            items = (_InterfaceInfo * count).from_address(data.value + 8)
            return [((wintypes.DWORD * 4)(*i.guid), i.state) for i in items]
        finally:
            self.api.WlanFreeMemory(data)

    def _query(self, guid, opcode: int, kind):
        size, data = wintypes.DWORD(), ctypes.c_void_p()
        self._check(self.api.WlanQueryInterface(
            self.handle, guid, opcode, None, ctypes.byref(size), ctypes.byref(data), None))
        try:
            if size.value < ctypes.sizeof(kind):
                raise OSError("short answer from WlanQueryInterface")
            return kind.from_buffer_copy(ctypes.string_at(data, ctypes.sizeof(kind)))
        finally:
            self.api.WlanFreeMemory(data)

    def _band(self, guid, connection: _Connection) -> str | None:
        bssid = bytes(connection.bssid)
        if bssid in self._bands:
            return self._bands[bssid]
        band = None
        try:
            band = self._band_from_bss_list(guid, connection)
        except OSError as exc:
            log.debug("BSS list not available: %s", exc)
        if band is None:
            try:
                return band_from_channel(self._query(guid, _OP_CHANNEL_NUMBER, wintypes.ULONG).value)
            except OSError:
                return None
        self._bands = {bssid: band}
        return band

    def _band_from_bss_list(self, guid, connection: _Connection) -> str | None:
        data = ctypes.c_void_p()
        self._check(self.api.WlanGetNetworkBssList(
            self.handle, guid, None, connection.bssType, False, None, ctypes.byref(data)))
        try:
            count = wintypes.DWORD.from_address(data.value + 4).value
            for entry in (_BssEntry * count).from_address(data.value + 8):
                if bytes(entry.bssid) == bytes(connection.bssid):
                    return band_from_khz(entry.frequencyKhz)
            return None
        finally:
            self.api.WlanFreeMemory(data)

    def read(self) -> tuple[bool, dict]:
        """(an adapter exists, wifi section)"""
        interfaces = self.interfaces()
        for guid, state in interfaces:
            if state != _CONNECTED:
                continue
            info = self._query(guid, _OP_CURRENT_CONNECTION, _Connection)
            return True, {
                "connected": True,
                "signal": min(100, info.signal),
                "band": self._band(guid, info),
                "rate": round(info.rxRate / 1000),
            }
        return bool(interfaces), {"connected": False}


class WifiReader:
    def __init__(self):
        self._native: _Native | None = None
        self._cache: dict = {"connected": False}
        self._next = 0.0
        self._warned = False
        self.available = False

    def read(self) -> dict:
        """Blocking, at most one real query every two seconds."""
        now = time.monotonic()
        if now >= self._next:
            self._next = now + POLL_SECONDS
            self._cache = self._poll()
        return self._cache

    def _poll(self) -> dict:
        try:
            if self._native is None:
                self._native = _Native()
            self.available, section = self._native.read()
            self._warned = False
            return section
        except Exception as exc:
            if self._native:
                self._native.close()
                self._native = None
            if not self._warned:
                log.warning("Native Wifi API failed (%s), trying netsh", exc)
                self._warned = True
        try:
            done = subprocess.run(
                [env.system32("netsh.exe"), "wlan", "show", "interfaces"],
                capture_output=True, stdin=subprocess.DEVNULL, timeout=5,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            section = parse_netsh(done.stdout.decode("mbcs", "replace"))
            self.available = section["connected"]
            return section
        except Exception as exc:
            log.debug("netsh failed: %s", exc)
            self.available = False
            return {"connected": False}

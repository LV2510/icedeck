"""One-second samples of GPU, CPU, memory, Wi-Fi and network speed."""

import logging
import time
from collections import deque

import psutil

from .wifi import WifiReader

log = logging.getLogger(__name__)
HISTORY = 60
_GIB = 2**30
_NVML_RETRY = 30.0


def mbps(byte_count: int, seconds: float) -> float:
    return round(max(0, byte_count) * 8 / 1e6 / seconds, 1) if seconds > 0 else 0.0


class GpuReader:
    def __init__(self):
        self._nvml = None
        self._device = None
        self._name = ""
        self._retry_at = 0.0

    def _open(self) -> None:
        import pynvml

        pynvml.nvmlInit()
        self._nvml = pynvml
        self._device = pynvml.nvmlDeviceGetHandleByIndex(0)
        name = pynvml.nvmlDeviceGetName(self._device)
        self._name = name.decode() if isinstance(name, bytes) else name

    def _memory(self, nvml):
        """Version 2 leaves out memory reserved by the driver, as nvidia-smi does."""
        try:
            return nvml.nvmlDeviceGetMemoryInfo(self._device, version=nvml.nvmlMemory_v2)
        except Exception:
            return nvml.nvmlDeviceGetMemoryInfo(self._device)

    def read(self) -> dict | None:
        now = time.monotonic()
        if self._device is None and now < self._retry_at:
            return None
        try:
            if self._device is None:
                self._open()
            nvml = self._nvml
            memory = self._memory(nvml)
            return {
                "name": self._name,
                "usage": int(nvml.nvmlDeviceGetUtilizationRates(self._device).gpu),
                "temp": int(nvml.nvmlDeviceGetTemperature(self._device, nvml.NVML_TEMPERATURE_GPU)),
                "vramUsed": round(memory.used / _GIB, 1),
                "vramTotal": round(memory.total / _GIB, 1),
            }
        except Exception as exc:  # no NVIDIA driver, or the driver is restarting
            log.info("GPU data not available: %s", exc)
            self.close()
            self._retry_at = now + _NVML_RETRY
            return None

    def close(self) -> None:
        if self._nvml:
            try:
                self._nvml.nvmlShutdown()
            except Exception:
                pass
        self._nvml = self._device = None


class NetReader:
    def __init__(self):
        self._last: dict | None = None
        self._last_at = 0.0
        self._loopback: set[str] = set()
        self._names: set[str] = set()

    def read(self) -> dict:
        counters, now = psutil.net_io_counters(pernic=True), time.monotonic()
        if set(counters) != self._names:
            self._names = set(counters)
            self._loopback = {
                name for name, addresses in psutil.net_if_addrs().items()
                if any(a.address == "::1" or a.address.startswith("127.") for a in addresses)
            }
        down = up = 0
        for name, value in counters.items():
            before = (self._last or {}).get(name)
            if before and name not in self._loopback:
                down += max(0, value.bytes_recv - before.bytes_recv)
                up += max(0, value.bytes_sent - before.bytes_sent)
        seconds = now - self._last_at if self._last is not None else 0
        self._last, self._last_at = counters, now
        return {"down": mbps(down, seconds), "up": mbps(up, seconds)}


class StatsReader:
    """`sample()` blocks for a few milliseconds; call it from one worker thread at a time."""

    def __init__(self):
        self._gpu = GpuReader()
        self._net = NetReader()
        self._wifi = WifiReader()
        psutil.cpu_percent(None)  # the first call only starts the measurement
        self._safe("net", self._net.read, None)

    @staticmethod
    def _safe(name, read, fallback):
        try:
            return read()
        except Exception as exc:
            log.warning("%s data not available: %s", name, exc)
            return fallback

    @property
    def has_wifi(self) -> bool:
        return self._wifi.available

    @staticmethod
    def _ram() -> dict:
        memory = psutil.virtual_memory()
        return {"used": round((memory.total - memory.available) / _GIB, 1), "total": round(memory.total / _GIB, 1)}

    def sample(self) -> dict:
        return {
            "t": int(time.time() * 1000),
            "gpu": self._gpu.read(),
            "cpu": {"usage": self._safe("cpu", lambda: max(0, min(100, round(psutil.cpu_percent(None)))), 0)},
            "ram": self._safe("ram", self._ram, {"used": 0.0, "total": 0.0}),
            "wifi": self._wifi.read(),
            "net": self._safe("net", self._net.read, {"down": 0.0, "up": 0.0}),
        }

    def close(self) -> None:
        self._gpu.close()


class History:
    def __init__(self):
        self._series = {name: deque(maxlen=HISTORY) for name in ("gpu", "cpu", "netDown", "netUp")}

    def add(self, stats: dict) -> None:
        if stats["gpu"]:
            self._series["gpu"].append(stats["gpu"]["usage"])
        self._series["cpu"].append(stats["cpu"]["usage"])
        self._series["netDown"].append(stats["net"]["down"])
        self._series["netUp"].append(stats["net"]["up"])

    def public(self) -> dict:
        return {"interval": 1000, **{name: list(values) for name, values in self._series.items()}}

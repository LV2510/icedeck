"""Lock, sleep, and restart/shutdown with a cancellable ten-second countdown."""

import asyncio
import ctypes
import logging
import subprocess
from ctypes import wintypes

from . import env
from .errors import ActionError

log = logging.getLogger(__name__)
COUNTDOWN = 10
_SLEEP_DELAY = 0.5  # lets the result reach the client first
_GRACE = 20  # still running this long after zero: someone cancelled it on the PC


def lock_pc() -> None:
    if env.dry_run():
        log.info("dry run: lock")
        return
    if not ctypes.WinDLL("user32", use_last_error=True).LockWorkStation():
        raise ActionError("failed", "Windows did not lock the PC")


def _enable_shutdown_privilege() -> None:
    """SetSuspendState needs SeShutdownPrivilege, which is present but off by default."""

    class Luid(ctypes.Structure):
        _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]

    class Privileges(ctypes.Structure):
        _fields_ = [("count", wintypes.DWORD), ("luid", Luid), ("attributes", wintypes.DWORD)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.LookupPrivilegeValueW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.POINTER(Luid)]
    advapi.AdjustTokenPrivileges.argtypes = [
        wintypes.HANDLE, wintypes.BOOL, ctypes.POINTER(Privileges), wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p,
    ]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    token = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0020 | 0x0008, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        wanted = Privileges(count=1, attributes=0x0002)
        if not advapi.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(wanted.luid)):
            raise ctypes.WinError(ctypes.get_last_error())
        advapi.AdjustTokenPrivileges(token, False, ctypes.byref(wanted), 0, None, None)
        if ctypes.get_last_error():
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(token)


def _suspend() -> None:
    try:
        _enable_shutdown_privilege()
        powrprof = ctypes.WinDLL("powrprof", use_last_error=True)
        powrprof.SetSuspendState.argtypes = [ctypes.c_ubyte] * 3
        powrprof.SetSuspendState.restype = ctypes.c_ubyte
        if not powrprof.SetSuspendState(0, 0, 0):  # returns after the PC has woken up
            log.error("sleep failed, error %d", ctypes.get_last_error())
    except OSError as exc:
        log.error("sleep failed: %s", exc)


def _shutdown(*args: str) -> None:
    if env.dry_run():
        log.info("dry run: shutdown %s", " ".join(args))
        return
    try:
        done = subprocess.run(
            [env.system32("shutdown.exe"), *args], capture_output=True, stdin=subprocess.DEVNULL,
            timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.error("shutdown.exe could not run: %s", exc)
        raise ActionError("failed", "Windows did not run the shutdown command") from exc
    if done.returncode:
        log.error("shutdown %s returned %d", args, done.returncode)
        raise ActionError("failed", f"Windows refused the request (code {done.returncode})")


class PowerService:
    """`on_change` is called with the public power object on every change."""

    def __init__(self, on_change=lambda state: None):
        self.on_change = on_change
        self._pending: str | None = None
        self._left = 0
        self._ticker: asyncio.Task | None = None
        self._sleeper: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    def public(self) -> dict:
        return {"pending": self._pending, "secondsLeft": self._left}

    def _set(self, pending: str | None, left: int) -> None:
        self._pending, self._left = pending, left
        self.on_change(self.public())

    async def lock(self) -> None:
        await asyncio.to_thread(lock_pc)

    async def sleep(self) -> None:
        if env.dry_run():
            log.info("dry run: sleep")
            return

        async def later():
            await asyncio.sleep(_SLEEP_DELAY)
            await asyncio.to_thread(_suspend)

        self._sleeper = asyncio.create_task(later())

    async def schedule(self, kind: str) -> None:
        """kind: "restart" or "shutdown"."""
        async with self._lock:
            if self._pending == kind:
                return
            if self._pending:  # Windows allows only one at a time
                await self._abort()
            await asyncio.to_thread(_shutdown, "/r" if kind == "restart" else "/s", "/t", str(COUNTDOWN))
            self._set(kind, COUNTDOWN)
            self._ticker = asyncio.create_task(self._count())

    async def cancel(self) -> None:
        async with self._lock:
            if self._pending:
                await self._abort()

    async def _abort(self) -> None:
        await asyncio.to_thread(_shutdown, "/a")
        self._stop_ticker()
        self._set(None, 0)

    def _stop_ticker(self) -> None:
        if self._ticker:
            self._ticker.cancel()
            self._ticker = None

    async def _count(self) -> None:
        loop = asyncio.get_running_loop()
        start = loop.time()
        for left in range(COUNTDOWN - 1, -1, -1):
            await asyncio.sleep(max(0, start + COUNTDOWN - left - loop.time()))
            self._set(self._pending, left)
        await asyncio.sleep(1 if env.dry_run() else _GRACE)
        self._ticker = None
        self._set(None, 0)

    def close(self) -> None:
        for task in (self._ticker, self._sleeper):
            if task:
                task.cancel()

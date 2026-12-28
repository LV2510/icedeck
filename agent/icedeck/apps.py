"""The list of Start-menu apps, cached for a few minutes."""

import asyncio
import json
import logging
import subprocess
import time

from . import env

log = logging.getLogger(__name__)
CACHE_SECONDS = 300
_SCRIPT = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
    "ConvertTo-Json -Compress -InputObject @(Get-StartApps | Select-Object Name,AppID)"
)


def read_start_apps() -> list[dict]:
    done = subprocess.run(
        [env.system32(r"WindowsPowerShell\v1.0\powershell.exe"), "-NoProfile", "-NonInteractive", "-Command", _SCRIPT],
        capture_output=True, stdin=subprocess.DEVNULL, timeout=30, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return parse_start_apps(done.stdout.decode("utf-8-sig", "replace"))


def parse_start_apps(text: str) -> list[dict]:
    seen: dict[str, dict] = {}
    for item in json.loads(text or "[]"):
        name, app_id = item.get("Name"), item.get("AppID")
        if isinstance(name, str) and name and isinstance(app_id, str) and app_id:
            seen.setdefault(app_id, {"name": name, "appId": app_id})
    return sorted(seen.values(), key=lambda a: (a["name"].casefold(), a["appId"]))


class AppList:
    def __init__(self, reader=read_start_apps):
        self._reader = reader
        self._apps: list[dict] = []
        self._loaded_at: float | None = None
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None

    @property
    def cached(self) -> list[dict]:
        return self._apps

    def ids(self) -> set[str]:
        return {a["appId"] for a in self._apps}

    async def get(self, max_age: float = CACHE_SECONDS) -> list[dict]:
        """Wait only for the first load; later refreshes run in the background."""
        if self._loaded_at is None:
            await self._load(max_age)
        elif time.monotonic() - self._loaded_at > max_age and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._load(max_age))
        return self._apps

    async def fresh(self, max_age: float) -> list[dict]:
        await self._load(max_age)
        return self._apps

    async def _load(self, max_age: float) -> None:
        async with self._lock:
            if self._loaded_at is not None and time.monotonic() - self._loaded_at <= max_age:
                return
            try:
                self._apps = await asyncio.to_thread(self._reader)
            except Exception as exc:  # keep the last good list
                log.warning("could not read the Start menu: %s", exc)
            self._loaded_at = time.monotonic()

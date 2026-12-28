"""Ties the services together: background loops, live connections and broadcasts."""

import asyncio
import json
import logging
import socket
import time

from . import __version__, launchers
from .actions import Actions
from .apps import AppList
from .audio import AudioService
from .config import Store
from .media import MediaService
from .power import PowerService
from .security import Pairing, RateLimiter
from .stats import History, StatsReader

log = logging.getLogger(__name__)
STATE_CHECK = 0.25
STATE_MAX_AGE = 5.0
QUEUE_SIZE = 64


class Connection:
    """One authenticated WebSocket. A slow client only ever delays itself."""

    def __init__(self, socket_, device_id: str):
        self.socket = socket_
        self.device_id = device_id
        self.limiter = RateLimiter()
        self.closing = False
        self._queue: asyncio.Queue = asyncio.Queue(QUEUE_SIZE)

    def send(self, message: dict) -> None:
        self._put(json.dumps(message, ensure_ascii=False))

    def _put(self, item) -> None:
        if self.closing:
            return
        try:
            self._queue.put_nowait(item)
        except asyncio.QueueFull:
            log.info("dropping a connection that stopped reading")
            self.close(1001)

    def close(self, code: int) -> None:
        if self.closing:
            return
        self.closing = True
        while not self._queue.empty():
            self._queue.get_nowait()
        self._queue.put_nowait(code)

    async def writer(self) -> None:
        while True:
            item = await self._queue.get()
            if isinstance(item, int):
                await self.socket.close(item)
                return
            await asyncio.wait_for(self.socket.send_text(item), 10)


class Agent:
    def __init__(self, store: Store, *, audio=None, media=None, stats=None, apps=None, power=None, pairing=None):
        self.store = store
        self.apps = apps or AppList()
        self.audio = audio or AudioService()
        self.media = media or MediaService(lambda: self.apps.cached)
        self.stats_reader = stats or StatsReader()
        self.power = power or PowerService()
        self.power.on_change = lambda state: self.broadcast({"type": "power", **state})
        self.pairing = pairing or Pairing()
        self.pairing.fixed = lambda: self.store.pairing_code
        self.actions = Actions(self)
        self.history = History()
        self.stats: dict = {}
        self.connections: set[Connection] = set()
        self.port = store.port
        self._rest_limits: dict[str, RateLimiter] = {}
        self._tasks: list[asyncio.Task] = []
        self._state_key = None
        self._state_sent = 0.0

    # -- lifecycle ----------------------------------------------------------

    async def start(self) -> None:
        self.audio.start()
        self.media.start()
        await asyncio.to_thread(self.audio.wait_ready)
        await asyncio.to_thread(self.media.wait_ready)
        if self.store.launchers is None:
            self.store.launchers = launchers.default_launchers(await self.apps.get())
            self._save_quietly()
        else:
            self._tasks.append(asyncio.create_task(self.apps.get()))
        await self._sample()
        self._tasks += [asyncio.create_task(self._stats_loop()), asyncio.create_task(self._state_loop())]

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self.power.close()
        await asyncio.to_thread(self.audio.stop)
        await asyncio.to_thread(self.media.stop)
        self.stats_reader.close()

    def _save_quietly(self) -> None:
        try:
            self.store.save()
        except OSError as exc:
            log.error("could not save config.json: %s", exc)

    # -- loops --------------------------------------------------------------

    async def _sample(self) -> None:
        self.stats = await asyncio.to_thread(self.stats_reader.sample)
        self.history.add(self.stats)

    async def _stats_loop(self) -> None:
        loop = asyncio.get_running_loop()
        due = loop.time() + 1
        while True:
            await asyncio.sleep(max(0, due - loop.time()))
            due = max(due + 1, loop.time())  # after a pause (sleep, load) do not send a burst
            try:
                await self._sample()
                self.broadcast({"type": "stats", **self.stats})
                self._check_config()
            except Exception:
                log.exception("stats loop")

    def _check_config(self) -> None:
        """Apply edits made to config.json by hand, and drop devices that were removed."""
        if self.store.refresh():
            log.info("config.json changed on disk, reloaded")
            if self.store.launchers is None:
                self.store.launchers = []
            self.broadcast_config()
        for connection in list(self.connections):
            if not self.store.has_device(connection.device_id):
                connection.close(4401)

    async def _state_loop(self) -> None:
        while True:
            await asyncio.sleep(STATE_CHECK)
            try:
                if self._state_changed() or time.monotonic() - self._state_sent >= STATE_MAX_AGE:
                    self.push_state()
            except Exception:
                log.exception("state loop")

    # -- messages -----------------------------------------------------------

    def state(self) -> dict:
        audio, media = self.audio.state, self.media.current
        return {
            "volume": audio.volume or 0,
            "muted": audio.muted,
            "mic": {"available": audio.mic is not None, "muted": bool(audio.mic)},
            "media": media.public() if media else None,
        }

    def _key(self):
        """What counts as a change. Normal playback progress does not; a seek does."""
        media = self.media.current
        if media is None:
            return self.audio.state, None, None
        start = None
        if media.position is not None:
            start = media.position - (media.at if media.playing else 0)
        return self.audio.state, (media.title, media.artist, media.playing, media.duration, media.app), start

    def _state_changed(self) -> bool:
        if self._state_key is None:
            return True
        (audio, media, start), (audio0, media0, start0) = self._key(), self._state_key
        if audio != audio0 or media != media0 or (start is None) != (start0 is None):
            return True
        return start is not None and abs(start - start0) > 1.5

    def push_state(self) -> None:
        self._state_key = self._key()
        self._state_sent = time.monotonic()
        self.broadcast({"type": "state", **self.state()})

    def public_launchers(self) -> list[dict]:
        ids = self.apps.ids()
        return [{**x, "available": launchers.is_available(x["target"], ids)} for x in self.store.launchers or []]

    async def launchers_ready(self) -> list[dict]:
        await self.apps.get()
        return self.public_launchers()

    async def hello(self, device_id: str) -> dict:
        items = await self.launchers_ready()
        return {
            "type": "hello",
            "version": __version__,
            "host": socket.gethostname(),
            "deviceId": device_id,
            "capabilities": {
                "gpu": self.stats.get("gpu") is not None,
                "wifi": self.stats_reader.has_wifi,
                "media": self.media.available,
                "mic": self.audio.state.mic is not None,
            },
            "launchers": items,
            "history": self.history.public(),
            "stats": self.stats,
            "state": self.state(),
            "power": self.power.public(),
        }

    def broadcast(self, message: dict) -> None:
        for connection in list(self.connections):
            connection.send(message)

    def broadcast_config(self) -> None:
        self.broadcast({"type": "config", "launchers": self.public_launchers()})

    # -- used by the server -------------------------------------------------

    async def replace_launchers(self, items) -> list[dict]:
        await self.apps.get()
        wanted = {
            x["target"].get("appId") for x in (items if isinstance(items, list) else [])
            if isinstance(x, dict) and isinstance(x.get("target"), dict) and isinstance(x["target"].get("appId"), str)
        }
        if wanted - self.apps.ids():  # perhaps installed a moment ago
            await self.apps.fresh(max_age=30)
        self.store.refresh()
        self.store.set_launchers(launchers.validate_update(items, self.store.launchers or [], self.apps.ids()))
        self.broadcast_config()
        return self.public_launchers()

    def rest_limiter(self, device_id: str) -> RateLimiter:
        return self._rest_limits.setdefault(device_id, RateLimiter())

    def remove_device(self, device_id: str) -> bool:
        try:
            removed = self.store.remove_device(device_id)
        finally:
            self._rest_limits.pop(device_id, None)
            for connection in list(self.connections):
                if connection.device_id == device_id:
                    connection.close(4401)
        return removed

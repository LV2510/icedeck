"""Now-playing information and transport control (Windows.Media.Control).

Runs its own asyncio loop on a separate thread: these calls go to other processes, and
a hung media player must not stall the server.
"""

import asyncio
import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from . import env, keys
from .errors import ActionError, unavailable

log = logging.getLogger(__name__)
POLL_SECONDS = 1.0
CALL_TIMEOUT = 2.0

_CHANGING, _PLAYING, _PAUSED = 2, 4, 5
_KEYS = {
    "playPause": keys.MEDIA_PLAY_PAUSE,
    "next": keys.MEDIA_NEXT,
    "previous": keys.MEDIA_PREVIOUS,
}


@dataclass(frozen=True)
class Media:
    title: str
    artist: str
    playing: bool
    position: float | None
    duration: float | None
    app: str
    at: float  # time.monotonic() when `position` was true

    def position_now(self) -> float | None:
        if self.position is None:
            return None
        value = self.position + (time.monotonic() - self.at if self.playing else 0.0)
        if self.duration is not None:
            value = min(value, self.duration)
        return round(max(0.0, value), 1)

    def public(self) -> dict:
        return {
            "title": self.title, "artist": self.artist, "playing": self.playing,
            "position": self.position_now(),
            "duration": None if self.duration is None else round(self.duration, 1),
            "app": self.app,
        }


def timeline(position: float, start: float, end: float, age: float | None, playing: bool):
    """(position, duration) in seconds, or (None, None) when the app reports no timeline.

    `age` is how long ago Windows last heard from the app; the position is that old.
    """
    duration = end - start
    if duration <= 0:
        return None, None
    value = position - start
    # Some apps never set the timestamp, which then reads as the year 1601.
    if playing and age is not None and 0 < age < 86_400:
        value += age
    return max(0.0, min(value, duration)), duration


def app_name(source_id: str, apps: list[dict]) -> str:
    for app in apps:
        if app["appId"].lower() == source_id.lower():
            return app["name"]
    name = source_id.rsplit("\\", 1)[-1]
    if name.lower().endswith(".exe"):
        name = name[:-4]
    elif "!" in name:
        name = name.split("!", 1)[0].split("_", 1)[0].rsplit(".", 1)[-1]
    return name[:1].upper() + name[1:]


class MediaService:
    def __init__(self, apps=lambda: []):
        self._apps = apps
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._manager = None
        self._stop: asyncio.Event | None = None
        self.available = False
        self.current: Media | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._main, name="icedeck-media", daemon=True)
        self._thread.start()

    def wait_ready(self, timeout: float = 5.0) -> None:
        self._ready.wait(timeout)

    def stop(self) -> None:
        if self._loop and self._stop:
            try:
                self._loop.call_soon_threadsafe(self._stop.set)
            except RuntimeError:
                return
            self._thread.join(3)

    def _main(self) -> None:
        try:
            asyncio.run(self._run())
        except Exception as exc:
            log.error("media thread ended: %s", exc)
        finally:
            self.available = False
            self.current = None
            self._loop = None
            self._ready.set()

    async def _run(self) -> None:
        self._stop = asyncio.Event()
        try:
            from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

            async def request():
                return await Manager.request_async()

            self._manager = await asyncio.wait_for(request(), 5)
            self.available = True
        except Exception as exc:
            log.warning("media sessions are not available: %s", exc)
        self._loop = asyncio.get_running_loop()
        if self._manager:
            await self._refresh()
        self._ready.set()
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), POLL_SECONDS)
            except TimeoutError:
                if self._manager:
                    await self._refresh()

    @staticmethod
    def _status(session) -> int:
        info = session.get_playback_info()
        return int(info.playback_status) if info else 0

    def _session(self):
        """The session to show and control: a playing one first, then a paused one."""
        found = []
        current = self._manager.get_current_session()
        for session in ([current] if current else []) + list(self._manager.get_sessions()):
            try:
                found.append((self._status(session), session))
            except Exception as exc:
                log.debug("media session skipped: %s", exc)
        for wanted in (_PLAYING, _CHANGING, _PAUSED):
            for status, session in found:
                if status == wanted:
                    return status, session
        return 0, None

    async def _refresh(self) -> None:
        try:
            status, session = self._session()
            if session is None:
                self.current = None
                return
            if status == _CHANGING:  # between two tracks: keep what is shown
                return

            async def properties():
                return await session.try_get_media_properties_async()

            info = await asyncio.wait_for(properties(), CALL_TIMEOUT)
            playing = status == _PLAYING
            position = duration = None
            times = session.get_timeline_properties()
            if times:
                age = None
                if times.last_updated_time:
                    age = (datetime.now(timezone.utc) - times.last_updated_time).total_seconds()
                position, duration = timeline(
                    times.position.total_seconds(), times.start_time.total_seconds(),
                    times.end_time.total_seconds(), age, playing)
            self.current = Media(
                title=info.title or "", artist=info.artist or "", playing=playing,
                position=position, duration=duration,
                app=app_name(session.source_app_user_model_id or "", self._apps()), at=time.monotonic())
        except Exception as exc:
            log.debug("media refresh failed: %s", exc)
            self.current = None

    async def _control(self, what: str) -> None:
        _, session = self._session()
        if session is None:
            raise unavailable("Nothing is playing")
        call = {
            "playPause": session.try_toggle_play_pause_async,
            "next": session.try_skip_next_async,
            "previous": session.try_skip_previous_async,
        }[what]

        async def run():
            return await call()

        if not await asyncio.wait_for(run(), CALL_TIMEOUT):
            raise ActionError("failed", "The media app did not accept the command")

    async def _control_and_refresh(self, what: str) -> None:
        await self._control(what)
        await asyncio.sleep(0.15)  # apps report the change a moment later
        await self._refresh()

    async def control(self, what: str) -> None:
        """Called on the server loop."""
        if env.dry_run():
            log.info("dry run: media %s", what)
            return
        if not self.available or not self._loop:
            await asyncio.to_thread(keys.press, (_KEYS[what],))
            return
        future = asyncio.run_coroutine_threadsafe(self._control_and_refresh(what), self._loop)
        try:
            await asyncio.wait_for(asyncio.wrap_future(future), 5)
        except ActionError:
            raise
        except Exception as exc:
            log.error("media %s failed: %r", what, exc)
            raise ActionError("failed", "The media app did not answer") from exc

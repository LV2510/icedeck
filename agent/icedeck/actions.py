"""Validation and dispatch of the actions in PROTOCOL.md section 5."""

import asyncio
import logging
import math

from . import launchers
from .errors import ActionError

log = logging.getLogger(__name__)


def _bad(message: str) -> ActionError:
    return ActionError("bad_args", message)


def _number(args: dict, key: str, low: int, high: int) -> int:
    value = args.get(key)
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise _bad(f"{key} must be a number from {low} to {high}")
    return round(value)


def _optional_bool(args: dict, key: str) -> bool | None:
    if key not in args:
        return None
    if type(args[key]) is not bool:
        raise _bad(f"{key} must be true or false")
    return args[key]


def _confirmed(args: dict) -> None:
    if args.get("confirm") is not True:
        raise ActionError("not_confirmed", "This action needs confirm: true")


class Actions:
    def __init__(self, agent):
        self._agent = agent
        self._table = {
            "volume.set": self._volume_set,
            "volume.step": self._volume_step,
            "volume.mute": self._volume_mute,
            "mic.mute": self._mic_mute,
            "media.playPause": lambda args: self._media("playPause"),
            "media.next": lambda args: self._media("next"),
            "media.previous": lambda args: self._media("previous"),
            "launch": self._launch,
            "power.lock": lambda args: agent.power.lock(),
            "power.sleep": self._sleep,
            "power.restart": lambda args: self._schedule("restart", args),
            "power.shutdown": lambda args: self._schedule("shutdown", args),
            "power.cancel": lambda args: agent.power.cancel(),
        }

    async def run(self, name, args) -> dict:
        """Run an action and return the `ok` part of a result message."""
        try:
            handler = self._table.get(name) if isinstance(name, str) else None
            if handler is None:
                raise ActionError("unknown_action", "Unknown action")
            args = {} if args is None else args
            if not isinstance(args, dict):
                raise _bad("args must be an object")
            await handler(args)
            return {"ok": True}
        except ActionError as exc:
            return {"ok": False, "error": exc.code, "message": exc.message}
        except Exception:
            log.exception("action failed")
            return {"ok": False, "error": "failed", "message": "Something went wrong on the PC"}

    async def _audio(self, future) -> None:
        try:
            await asyncio.wait_for(asyncio.wrap_future(future), 5)
        except TimeoutError:
            raise ActionError("failed", "The audio system did not answer") from None
        self._agent.push_state()

    async def _volume_set(self, args) -> None:
        level = _number(args, "level", 0, 100)
        await self._audio(self._agent.audio.set_volume(level))

    async def _volume_step(self, args) -> None:
        delta = _number(args, "delta", -100, 100)
        await self._audio(self._agent.audio.step_volume(delta))

    async def _volume_mute(self, args) -> None:
        on = _optional_bool(args, "on")
        await self._audio(self._agent.audio.mute(on))

    async def _mic_mute(self, args) -> None:
        on = _optional_bool(args, "on")
        await self._audio(self._agent.audio.mute_mic(on))

    async def _media(self, what: str) -> None:
        await self._agent.media.control(what)
        self._agent.push_state()

    async def _launch(self, args) -> None:
        ident = args.get("id")
        if not isinstance(ident, str):
            raise _bad("id must be a launcher id")
        launcher = next((x for x in self._agent.store.launchers or [] if x["id"] == ident), None)
        if launcher is None:
            raise ActionError("not_found", "That launcher no longer exists")
        if launcher["target"]["type"] == "app":
            await self._agent.apps.get()
        await asyncio.to_thread(launchers.run, launcher, self._agent.apps.ids())

    async def _sleep(self, args) -> None:
        _confirmed(args)
        await self._agent.power.sleep()

    async def _schedule(self, kind: str, args) -> None:
        _confirmed(args)
        await self._agent.power.schedule(kind)

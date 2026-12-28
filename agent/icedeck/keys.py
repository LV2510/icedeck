"""Fixed keyboard shortcuts and media keys through SendInput."""

import ctypes
import logging
from ctypes import wintypes

from . import env
from .errors import ActionError

log = logging.getLogger(__name__)

LWIN, SHIFT, TAB, SNAPSHOT = 0x5B, 0x10, 0x09, 0x2C
MEDIA_NEXT, MEDIA_PREVIOUS, MEDIA_PLAY_PAUSE = 0xB0, 0xB1, 0xB3

PRESETS: dict[str, tuple[int, ...]] = {
    "screenshot": (LWIN, SNAPSHOT),
    "snip": (LWIN, SHIFT, ord("S")),
    "showDesktop": (LWIN, ord("D")),
    "taskView": (LWIN, TAB),
    "fileExplorer": (LWIN, ord("E")),
    "settings": (LWIN, ord("I")),
}
_EXTENDED = {LWIN, SNAPSHOT, MEDIA_NEXT, MEDIA_PREVIOUS, MEDIA_PLAY_PAUSE}
_KEYUP, _EXTENDEDKEY = 0x0002, 0x0001


class _MouseInput(ctypes.Structure):  # present only so the union has its real size
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class _KeyInput(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class _Union(ctypes.Union):
    _fields_ = [("mi", _MouseInput), ("ki", _KeyInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _Union)]


def build(combo: tuple[int, ...]) -> ctypes.Array:
    """Press the keys in order, then release them in reverse order."""
    events = []
    for keys, up in ((combo, 0), (tuple(reversed(combo)), _KEYUP)):
        for vk in keys:
            item = _Input(type=1)
            item.u.ki = _KeyInput(vk, 0, up | (_EXTENDEDKEY if vk in _EXTENDED else 0), 0, 0)
            events.append(item)
    return (_Input * len(events))(*events)


def press(combo: tuple[int, ...]) -> None:
    if env.dry_run():
        log.info("dry run: key combination %s", [hex(k) for k in combo])
        return
    events = build(combo)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    sent = user32.SendInput(len(events), events, ctypes.sizeof(_Input))
    if sent != len(events):
        if sent:  # never leave a modifier held down
            releases = (_Input * len(combo))(*events[len(combo):])
            user32.SendInput(len(combo), releases, ctypes.sizeof(_Input))
        log.error("SendInput sent %d of %d events, error %d", sent, len(events), ctypes.get_last_error())
        raise ActionError("failed", "Windows did not accept the key press")

"""Start IceDeck at sign-in through the per-user Run key. No admin rights needed."""

import logging
import sys
from pathlib import Path

from . import env

log = logging.getLogger(__name__)
_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_NAME = "IceDeck"


def command() -> str:
    """pythonw.exe shows no console window; -P keeps the current folder off the import path."""
    return f'"{Path(sys.executable).with_name("pythonw.exe")}" -P -m icedeck run'


def status() -> str | None:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY) as key:
            return winreg.QueryValueEx(key, _NAME)[0]
    except FileNotFoundError:
        return None


def enable() -> None:
    if env.dry_run():
        log.info("dry run: autostart enable: %s", command())
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _KEY) as key:
        winreg.SetValueEx(key, _NAME, 0, winreg.REG_SZ, command())


def disable() -> None:
    if env.dry_run():
        log.info("dry run: autostart disable")
        return
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, _NAME)
    except FileNotFoundError:
        pass

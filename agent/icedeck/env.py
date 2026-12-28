"""Environment settings shared by every module."""

import os
from pathlib import Path


def dry_run() -> bool:
    return os.environ.get("ICEDECK_DRY_RUN") == "1"


def data_dir() -> Path:
    override = os.environ.get("ICEDECK_HOME")
    return Path(override) if override else Path.home() / ".icedeck"


def web_dir() -> Path:
    override = os.environ.get("ICEDECK_WEB_DIR")
    return Path(override) if override else Path(__file__).resolve().parents[2] / "web" / "dist"


def system32(name: str) -> str:
    """Absolute path of a system program, so PATH can never redirect it."""
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", name)

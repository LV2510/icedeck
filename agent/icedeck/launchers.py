"""Launcher validation, defaults and execution (PROTOCOL.md section 3)."""

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from . import env, keys
from .errors import ActionError, ApiError, unavailable

log = logging.getLogger(__name__)

MAX_LAUNCHERS = 6
ICONS = frozenset(
    "waveform music tab doc calendar capture globe folder terminal chat mail video code game "
    "star bolt camera note cloud app".split()
)
_ID = re.compile(r"[a-z0-9-]{1,40}")

# Used when a default app is not installed yet: the launcher starts working once it is.
_KNOWN_APP_IDS = {
    "Granola": "com.granola.app",
    "Spotify": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify",
}


class LauncherError(ValueError):
    pass


def _text(value, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LauncherError(f"{name} must be a non-empty string")
    if len(value) > limit:
        raise LauncherError(f"{name} is longer than {limit} characters")
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise LauncherError(f"{name} contains control characters")
    return value


def valid_url(url) -> bool:
    if not isinstance(url, str) or len(url) > 2048 or any(ord(c) <= 32 or c in '"<>\x7f' for c in url):
        return False
    try:
        parts = urlsplit(url)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def clean_target(target) -> dict:
    if not isinstance(target, dict):
        raise LauncherError("target must be an object")
    kind = target.get("type")
    if kind == "app":
        return {"type": "app", "appId": _text(target.get("appId"), "appId", 1024)}
    if kind == "url":
        if not valid_url(target.get("url")):
            raise LauncherError("url must be an http:// or https:// address of at most 2048 characters")
        return {"type": "url", "url": target["url"]}
    if kind == "chromeTab":
        return {"type": "chromeTab"}
    if kind == "keys":
        preset = target.get("preset")
        if not isinstance(preset, str) or preset not in keys.PRESETS:
            raise LauncherError("unknown keys preset")
        return {"type": "keys", "preset": preset}
    if kind == "command":
        args = target.get("args", [])
        if not isinstance(args, list) or not all(isinstance(a, str) and "\0" not in a for a in args):
            raise LauncherError("args must be a list of strings")
        return {"type": "command", "path": _text(target.get("path"), "path", 1024), "args": list(args)}
    raise LauncherError("unknown target type")


def clean_launcher(item, used_ids: set[str]) -> dict:
    """Check one launcher's shape and return it with only the known fields."""
    if not isinstance(item, dict):
        raise LauncherError("must be an object")
    ident = item.get("id")
    if not isinstance(ident, str) or not _ID.fullmatch(ident):
        raise LauncherError("id must be 1 to 40 characters from a-z, 0-9 and -")
    if ident in used_ids:
        raise LauncherError("id is used twice")
    label = _text(item.get("label"), "label", 20)
    icon = item.get("icon")
    if not isinstance(icon, str) or icon not in ICONS:
        raise LauncherError("unknown icon")
    return {"id": ident, "label": label, "icon": icon, "target": clean_target(item.get("target"))}


def validate_update(items, existing: list[dict], app_ids: set[str]) -> list[dict]:
    """Validate a list sent by a client. Raises ApiError."""
    if not isinstance(items, list):
        raise ApiError(400, "bad_request", "launchers must be a list")
    if len(items) > MAX_LAUNCHERS:
        raise ApiError(400, "bad_launcher", f"launchers[{MAX_LAUNCHERS}]: at most {MAX_LAUNCHERS} launchers are allowed")
    current = {x["id"]: x["target"] for x in existing}
    result: list[dict] = []
    for index, item in enumerate(items):
        # Checked before the shape, so a malformed command target is still "file only".
        sent = item.get("target") if isinstance(item, dict) else None
        is_command = isinstance(sent, dict) and sent.get("type") == "command"
        try:
            launcher = clean_launcher(item, {x["id"] for x in result})
        except LauncherError as exc:
            if is_command and str(exc).startswith(("args", "path")):
                raise _file_only(index) from None
            raise ApiError(400, "bad_launcher", f"launchers[{index}]: {exc}") from None
        target = launcher["target"]
        unchanged = current.get(launcher["id"]) == target
        if is_command and not unchanged:
            raise _file_only(index)
        # A default app that is not installed must survive edits to the other launchers.
        if target["type"] == "app" and target["appId"] not in app_ids and not unchanged:
            raise ApiError(400, "bad_launcher", f"launchers[{index}]: that app is not installed on this PC")
        result.append(launcher)
    return result


def _file_only(index: int) -> ApiError:
    return ApiError(
        403, "file_only",
        f"launchers[{index}]: command launchers can only be added or changed in config.json on the PC",
    )


def default_launchers(apps: list[dict]) -> list[dict]:
    by_name = {a["name"].lower(): a["appId"] for a in apps}

    def app(ident, label, icon):
        app_id = by_name.get(label.lower(), _KNOWN_APP_IDS[label])
        return {"id": ident, "label": label, "icon": icon, "target": {"type": "app", "appId": app_id}}

    return [
        app("granola", "Granola", "waveform"),
        app("spotify", "Spotify", "music"),
        {"id": "chrome-tab", "label": "Chrome new tab", "icon": "tab", "target": {"type": "chromeTab"}},
        {"id": "notion", "label": "Notion", "icon": "doc",
         "target": {"type": "url", "url": "https://www.notion.so"}},
        {"id": "calendar", "label": "Calendar", "icon": "calendar",
         "target": {"type": "url", "url": "https://calendar.google.com"}},
        {"id": "screenshot", "label": "Screenshot", "icon": "capture",
         "target": {"type": "keys", "preset": "screenshot"}},
    ]


def find_chrome() -> str | None:
    try:
        import winreg

        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                value = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
            except OSError:
                continue
            path = value.strip().strip('"')
            if os.path.isfile(path):
                return path
    except ImportError:
        pass
    for base in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        folder = os.environ.get(base)
        if folder:
            path = os.path.join(folder, "Google", "Chrome", "Application", "chrome.exe")
            if os.path.isfile(path):
                return path
    return None


def _command_path(path: str) -> str | None:
    path = os.path.expandvars(path)
    if os.path.isabs(path):
        return path if os.path.isfile(path) else None
    return shutil.which(path)


def is_available(target: dict, app_ids: set[str]) -> bool:
    kind = target["type"]
    if kind == "app":
        return target["appId"] in app_ids
    if kind == "chromeTab":
        return find_chrome() is not None
    if kind == "command":
        return _command_path(target["path"]) is not None
    return True


def _spawn(args: list[str], cwd: str | None = None) -> None:
    subprocess.Popen(
        args, cwd=cwd or str(Path.home()), close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def run(launcher: dict, app_ids: set[str]) -> None:
    """Carry out a launcher. Blocking; call from a worker thread."""
    target = launcher["target"]
    if not is_available(target, app_ids):
        raise unavailable(f"{launcher['label']} is not installed")
    if env.dry_run():
        log.info("dry run: launch %s (%s)", launcher["id"], target["type"])
        return
    try:
        match target["type"]:
            case "app":
                explorer = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")
                _spawn([explorer, "shell:AppsFolder\\" + target["appId"]])
            case "url":
                os.startfile(target["url"])
            case "chromeTab":
                _spawn([find_chrome(), "chrome://newtab"])
            case "keys":
                keys.press(keys.PRESETS[target["preset"]])
            case "command":
                path = _command_path(target["path"])
                _spawn([path, *target["args"]], cwd=os.path.dirname(path))
    except OSError as exc:
        log.error("launch %s failed: %s", launcher["id"], exc)
        raise ActionError("failed", f"{launcher['label']} could not be started") from exc

"""config.json: port, launchers, paired devices (token hashes only) and an optional fixed pairing code."""

import hmac
import json
import logging
import os
import secrets
import shutil
import time
from pathlib import Path

from .launchers import LauncherError, clean_launcher
from .security import hash_token, is_pairing_code

log = logging.getLogger(__name__)
DEFAULT_PORT = 8765
LAST_SEEN_SAVE_MS = 60_000


def now_ms() -> int:
    return int(time.time() * 1000)


class Store:
    """Holds the settings in memory and mirrors them to disk.

    The file may also be edited by hand while the agent runs (that is the only way to
    add `command` launchers or a fixed pairing code), so `refresh()` picks up outside changes.
    """

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.path = self.folder / "config.json"
        self.port = DEFAULT_PORT
        self.launchers: list[dict] | None = None  # None until defaults are chosen
        self.devices: list[dict] = []
        self.pairing_code: str | None = None  # fixed code, only ever set in the file
        self._pairing_entry: dict = {}  # the key as written, so that save() keeps it
        self._mtime: int | None = None
        self.folder.mkdir(parents=True, exist_ok=True)
        self.first_run = not self.path.exists()
        self.refresh()

    # -- file ---------------------------------------------------------------

    def _stat(self) -> int | None:
        try:
            return self.path.stat().st_mtime_ns
        except OSError:
            return None

    def refresh(self) -> bool:
        """Reload when the file changed on disk. Returns True if anything was reloaded."""
        mtime = self._stat()
        if mtime is None or mtime == self._mtime:
            return False
        self._mtime = mtime
        try:
            data = json.loads(self.path.read_text("utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("the top level must be an object")
        except (OSError, ValueError) as exc:
            log.error("config.json cannot be read, keeping the settings in memory: %s", exc)
            self._backup()
            return False
        self._load(data)
        return True

    def _load(self, data: dict) -> None:
        port = data.get("port", DEFAULT_PORT)
        if type(port) is int and 0 < port < 65536:
            self.port = port
        else:
            log.error("config.json: bad port, using %d", self.port)

        raw = data.get("launchers")
        if isinstance(raw, list):
            kept, problems = [], False
            for index, item in enumerate(raw):
                try:
                    if len(kept) >= 6:
                        raise LauncherError("at most 6 launchers are allowed")
                    kept.append(clean_launcher(item, {x["id"] for x in kept}))
                except LauncherError as exc:
                    problems = True
                    log.error("config.json: launchers[%d] ignored: %s", index, exc)
            if problems:
                self._backup()
            self.launchers = kept

        devices = data.get("devices")
        self.devices = [
            {
                "id": d["id"],
                "name": str(d.get("name", "Device"))[:40],
                "tokenHash": d["tokenHash"],
                "createdAt": d.get("createdAt", 0),
                "lastSeenAt": d.get("lastSeenAt", 0),
            }
            for d in (devices if isinstance(devices, list) else [])
            if isinstance(d, dict) and isinstance(d.get("id"), str) and isinstance(d.get("tokenHash"), str)
        ]

        previous, self.pairing_code = self.pairing_code, None
        self._pairing_entry = {k: data[k] for k in ("pairingCode",) if k in data}
        if self._pairing_entry:
            if is_pairing_code(data["pairingCode"]):
                self.pairing_code = data["pairingCode"]
            else:
                log.error("config.json: pairingCode ignored, it must be a string of 6 digits")
        if self.pairing_code and self.pairing_code != previous:
            log.warning("a fixed pairing code is in use, which is less safe than one-time codes")

    def _backup(self) -> None:
        try:
            shutil.copyfile(self.path, self.path.with_suffix(".json.bak"))
        except OSError as exc:
            log.warning("could not back up config.json: %s", exc)

    def save(self) -> None:
        data = {"port": self.port, **self._pairing_entry, "launchers": self.launchers or [], "devices": self.devices}
        temp = self.path.with_suffix(f".{os.getpid()}.tmp")
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        for attempt in range(5):
            try:
                os.replace(temp, self.path)
                break
            except PermissionError:  # an editor or virus scanner holds the file for a moment
                if attempt == 4:
                    temp.unlink(missing_ok=True)
                    raise
                time.sleep(0.05)
        self._mtime = self._stat()

    # -- launchers ----------------------------------------------------------

    def set_launchers(self, launchers: list[dict]) -> None:
        previous = self.launchers
        self.launchers = launchers
        try:
            self.save()
        except OSError:
            self.launchers = previous
            raise

    # -- devices ------------------------------------------------------------

    def add_device(self, name: str, token: str) -> dict:
        self.refresh()
        now = now_ms()
        device = {
            "id": "d_" + secrets.token_hex(4),
            "name": name,
            "tokenHash": hash_token(token),
            "createdAt": now,
            "lastSeenAt": now,
        }
        self.devices.append(device)
        try:
            self.save()
        except OSError:
            self.devices.remove(device)
            raise
        return device

    def device_for_token(self, token: str) -> dict | None:
        digest, found = hash_token(token), None
        for device in self.devices:
            if hmac.compare_digest(device["tokenHash"].encode(), digest.encode()):
                found = device
        return found

    def has_device(self, device_id: str) -> bool:
        return any(d["id"] == device_id for d in self.devices)

    def touch(self, device: dict) -> None:
        now = now_ms()
        if now - device["lastSeenAt"] >= LAST_SEEN_SAVE_MS:
            self.refresh()
            for d in self.devices:
                if d["id"] == device["id"]:
                    d["lastSeenAt"] = now
            try:
                self.save()
            except OSError as exc:
                log.warning("could not save config.json: %s", exc)

    def remove_device(self, device_id: str) -> bool:
        self.refresh()
        if not self.has_device(device_id):
            return False
        self.devices = [d for d in self.devices if d["id"] != device_id]
        # A failed save raises, but the device is already locked out of this process.
        self.save()
        return True

    def public_devices(self) -> list[dict]:
        return [{k: d[k] for k in ("id", "name", "createdAt", "lastSeenAt")} for d in self.devices]

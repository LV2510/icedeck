"""Client address, Host and Origin checks, pairing codes and rate limiting."""

import hashlib
import hmac
import ipaddress
import secrets
import socket
import time
from collections import deque
from urllib.parse import urlsplit

from .errors import ApiError

CODE_TTL = 300
MAX_ATTEMPTS = 5
LOCK_SECONDS = 60

_NETWORKS = [
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8", "::1/128",
        "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",
        "169.254.0.0/16", "fe80::/10",
    )
]


def _ip(text: str | None):
    try:
        ip = ipaddress.ip_address(text or "")
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def is_local_ip(text: str | None) -> bool:
    ip = _ip(text)
    return ip is not None and any(ip.version == n.version and ip in n for n in _NETWORKS)


def is_loopback_ip(text: str | None) -> bool:
    ip = _ip(text)
    return ip is not None and ip.is_loopback


def split_host(value: str | None) -> tuple[str, int | None] | None:
    """Split a Host header (or URL authority) into (lower-case host, port)."""
    if not value or any(c in value for c in "@/\\?# \t"):
        return None
    try:
        parts = urlsplit("//" + value)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    return (host.lower(), port) if host else None


def host_allowed(value: str | None) -> bool:
    parsed = split_host(value)
    if not parsed:
        return False
    name = socket.gethostname().lower()
    return parsed[0] in ("localhost", name, name + ".local") or is_local_ip(parsed[0])


def host_is_loopback_name(value: str | None) -> bool:
    parsed = split_host(value)
    return parsed is not None and parsed[0] in ("localhost", "127.0.0.1")


def origin_allowed(origin: str | None, host: str | None) -> bool:
    """True when Origin is absent or names the same host and port as Host."""
    if origin is None:
        return True
    scheme, sep, authority = origin.partition("://")
    default = {"http": 80, "https": 443}.get(scheme.lower())
    a, b = split_host(authority), split_host(host)
    if not sep or default is None or not a or not b:
        return False
    return (a[0], a[1] or default) == (b[0], b[1] or default)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()


def is_pairing_code(value) -> bool:
    return isinstance(value, str) and len(value) == 6 and value.isascii() and value.isdigit()


class Pairing:
    """One single-use code at a time, with a lock after repeated wrong guesses.

    When `fixed()` returns a code, that one replaces the random codes: it never expires
    and stays valid after use. The lock works the same way.
    """

    def __init__(self, clock=time.monotonic):
        self.fixed = lambda: None  # the agent points this at the settings
        self._clock = clock
        self._code: str | None = None
        self._expires = 0.0
        self._attempts = 0
        self._locked_until = 0.0

    def new_code(self) -> tuple[str, int | None]:
        """A new code and its lifetime, or the fixed code and None."""
        if fixed := self.fixed():
            return fixed, None
        self._code = f"{secrets.randbelow(10**6):06d}"
        self._expires = self._clock() + CODE_TTL
        self._attempts = 0
        return self._code, CODE_TTL

    def current(self) -> tuple[str, int | None]:
        """The code to show now: the live one, or a new one."""
        left = self._expires - self._clock()
        if self.fixed() or self._code is None or left < 1:
            return self.new_code()
        return self._code, int(left)

    def redeem(self, code: str) -> None:
        """Accept the code (a random one is used up), or raise ApiError."""
        now = self._clock()
        if now < self._locked_until:
            retry = max(1, int(self._locked_until - now + 0.999))
            raise ApiError(429, "locked", "Too many wrong codes. Try again shortly.", retryAfter=retry)
        live = self.fixed() or (self._code if now < self._expires else None)
        if live and hmac.compare_digest(live, code):
            self._code = None
            self._attempts = 0
            return
        self._attempts += 1
        if self._attempts >= MAX_ATTEMPTS:
            self._code = None
            self._attempts = 0
            self._locked_until = now + LOCK_SECONDS
        raise ApiError(403, "bad_code", "That code is wrong, expired or already used.")


class RateLimiter:
    """At most `limit` events in any one-second window."""

    def __init__(self, limit: int = 20, clock=time.monotonic):
        self._limit = limit
        self._clock = clock
        self._times: deque[float] = deque()

    def allow(self) -> bool:
        now = self._clock()
        while self._times and now - self._times[0] >= 1.0:
            self._times.popleft()
        if len(self._times) >= self._limit:
            return False
        self._times.append(now)
        return True

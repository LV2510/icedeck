"""The addresses an iPad can use to reach this PC."""

import ipaddress
import socket

import psutil

_PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def _primary() -> str | None:
    """Address of the interface with the default route. Connecting UDP sends no packet."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            return probe.getsockname()[0]
        except OSError:
            return None


def lan_addresses() -> list[str]:
    stats, found = psutil.net_if_stats(), []
    for name, addresses in psutil.net_if_addrs().items():
        if name in stats and not stats[name].isup:
            continue
        for item in addresses:
            if item.family == socket.AF_INET and any(ipaddress.ip_address(item.address) in n for n in _PRIVATE):
                found.append(item.address)
    primary = _primary()
    return sorted(dict.fromkeys(found), key=lambda a: a != primary)


def lan_urls(port: int) -> list[str]:
    return [f"http://{address}:{port}/" for address in lan_addresses()]

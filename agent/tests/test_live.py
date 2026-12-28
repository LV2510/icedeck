import asyncio
import time

import pytest

from icedeck import keys, power
from icedeck.apps import parse_start_apps
from icedeck.audio import AudioState
from icedeck.errors import ActionError
from icedeck.media import Media, app_name, timeline
from icedeck.power import PowerService
from icedeck.stats import mbps
from icedeck.wifi import band_from_channel, band_from_khz, parse_netsh


@pytest.fixture
def ws(paired):
    with paired.websocket_connect("/ws") as socket:
        socket.send_json({"type": "auth", "token": paired.token})
        socket.hello = socket.receive_json()
        yield socket


def wait_for(ws, kind, accept=lambda m: True):
    for _ in range(100):
        message = ws.receive_json()
        if message["type"] == kind and accept(message):
            return message
    raise AssertionError(f"no {kind}")


def act(ws, name, args=None, ident="a1"):
    ws.send_json({"type": "action", "id": ident, "name": name, **({} if args is None else {"args": args})})
    return wait_for(ws, "result", lambda m: m["id"] == ident)


def test_hello(ws, paired):
    hello = ws.hello
    assert set(hello) == {"type", "version", "host", "deviceId", "capabilities", "launchers", "history",
                          "stats", "state", "power"}
    assert hello["deviceId"] == paired.device_id
    assert hello["capabilities"] == {"gpu": True, "wifi": True, "media": True, "mic": True}
    assert hello["history"]["interval"] == 1000 and hello["history"]["netDown"][-1] == 42.6
    assert hello["state"] == {"volume": 46, "muted": False, "mic": {"available": True, "muted": True}, "media": None}
    assert hello["power"] == {"pending": None, "secondsLeft": 0}
    assert "type" not in hello["stats"] and len(hello["launchers"]) == 6


def test_stats_shape(ws):
    stats = wait_for(ws, "stats")
    assert set(stats) == {"type", "t", "gpu", "cpu", "ram", "wifi", "net"}
    assert set(stats["gpu"]) == {"name", "usage", "temp", "vramUsed", "vramTotal"}


def test_real_stats_types():
    """Reading the real sensors has no side effects."""
    from icedeck.stats import StatsReader

    reader = StatsReader()
    sample = reader.sample()
    reader.close()
    assert type(sample["t"]) is int and sample["t"] > 1_700_000_000_000
    assert type(sample["cpu"]["usage"]) is int and 0 <= sample["cpu"]["usage"] <= 100
    assert 0 < sample["ram"]["used"] <= sample["ram"]["total"]
    assert type(sample["net"]["down"]) is float
    if sample["gpu"]:
        assert type(sample["gpu"]["usage"]) is int and type(sample["gpu"]["temp"]) is int
    assert set(sample["wifi"]) in ({"connected"}, {"connected", "signal", "band", "rate"})


def test_units():
    assert mbps(1_250_000, 1) == 10.0 and mbps(1_250_000, 2) == 5.0 and mbps(-5, 1) == 0 and mbps(5, 0) == 0
    assert [band_from_khz(k) for k in (2437000, 5220000, 5955000, 1)] == ["2.4 GHz", "5 GHz", "6 GHz", None]
    assert band_from_channel(6) == "2.4 GHz" and band_from_channel(44) == "5 GHz"


def test_netsh_fallback_any_language():
    english = ("\r\n    State : connected\r\n    Band                   : 5 GHz\r\n    Channel : 44\r\n"
               "    Receive rate (Mbps)    : 585\r\n    Transmit rate (Mbps)   : 300\r\n    Signal : 77% \r\n")
    spanish = ("\n    Estado : conectado\n    Banda : 2,4 GHz\n    Velocidad de recepci\u00f3n (Mbps) : 144.4\n"
               "    Velocidad de transmisi\u00f3n (Mbps) : 72\n    Se\u00f1al : 60%\n")
    assert parse_netsh(english) == {"connected": True, "signal": 77, "band": "5 GHz", "rate": 585}
    assert parse_netsh(spanish) == {"connected": True, "signal": 60, "band": "2.4 GHz", "rate": 144}
    assert parse_netsh("    State : disconnected\n") == {"connected": False}


def test_volume_actions(ws):
    assert act(ws, "volume.step", {"delta": 5}) == {"type": "result", "id": "a1", "ok": True}
    assert act(ws, "volume.step", {"delta": 100})["ok"]
    assert act(ws, "volume.set", {"level": 30})["ok"]
    assert act(ws, "volume.mute")["ok"]
    assert act(ws, "mic.mute", {"on": False})["ok"]
    state = wait_for(ws, "state")
    assert (state["volume"], state["muted"], state["mic"]["muted"]) == (30, True, False)


def test_volume_is_clamped(paired, agent):
    def step(delta):
        assert paired.post("/api/action", json={"name": "volume.step", "args": {"delta": delta}}).json() == {"ok": True}
        return agent.audio.state.volume

    assert step(100) == 100 and step(-100) == 0 and step(7) == 7


def test_media_and_push(ws, agent):
    assert act(ws, "media.next")["ok"] and agent.media.calls == ["next"]
    agent.media.current = Media("T", "A", True, 10.0, 200.0, "Spotify", time.monotonic())
    media = wait_for(ws, "state", lambda m: m["media"])["media"]
    assert set(media) == {"title", "artist", "playing", "position", "duration", "app"} and media["position"] >= 10


@pytest.mark.parametrize("name,args,error", [
    ("volume.set", {}, "bad_args"), ("volume.set", {"level": 101}, "bad_args"), ("volume.set", {"level": "5"}, "bad_args"),
    ("volume.set", {"level": True}, "bad_args"), ("volume.step", {"delta": -101}, "bad_args"), ("volume.set", [], "bad_args"),
    ("volume.mute", {"on": 1}, "bad_args"), ("mic.mute", {"on": None}, "bad_args"), ("launch", {}, "bad_args"),
    ("launch", {"id": "nope"}, "not_found"), ("launch", {"id": "spotify"}, "unavailable"),
    ("power.sleep", {}, "not_confirmed"), ("power.restart", {"confirm": "true"}, "not_confirmed"),
    ("power.shutdown", {"confirm": 1}, "not_confirmed"), ("format.disk", {}, "unknown_action"), ("", None, "unknown_action"),
])
def test_action_errors(paired, name, args, error):
    reply = paired.post("/api/action", json={"name": name, "args": args})
    assert reply.status_code == 200
    assert (reply.json()["ok"], reply.json()["error"]) == (False, error) and reply.json()["message"]


def test_action_malformed(paired):
    assert paired.post("/api/action", json={}).status_code == 400
    assert paired.post("/api/action", json=[]).json()["error"] == "bad_request"


def test_dry_run_launch_lock_sleep(paired):
    for name, args in (("launch", {"id": "granola"}), ("launch", {"id": "notion"}), ("launch", {"id": "screenshot"}),
                       ("power.lock", None), ("power.sleep", {"confirm": True}), ("power.cancel", None)):
        assert paired.post("/api/action", json={"name": name, "args": args}).json() == {"ok": True}


def test_power_countdown_and_cancel(ws):
    assert act(ws, "power.restart", {"confirm": True})["ok"]
    assert wait_for(ws, "power", lambda m: m["secondsLeft"] == 9)["pending"] == "restart"
    assert act(ws, "power.shutdown", {"confirm": True}, "a2")["ok"]
    assert act(ws, "power.cancel", None, "a3")["ok"]


def test_power_messages(monkeypatch):
    calls, seen = [], []
    monkeypatch.setattr(power, "_shutdown", lambda *a: calls.append(a))
    monkeypatch.setattr(power, "COUNTDOWN", 2)

    async def run():
        service = PowerService(seen.append)
        await service.schedule("restart")
        await service.schedule("restart")
        await service.schedule("shutdown")
        await asyncio.sleep(1.2)
        await service.cancel()
        await service.cancel()

    asyncio.run(run())
    assert calls == [("/r", "/t", "2"), ("/a",), ("/s", "/t", "2"), ("/a",)]
    assert seen == [
        {"pending": "restart", "secondsLeft": 2}, {"pending": None, "secondsLeft": 0},
        {"pending": "shutdown", "secondsLeft": 2}, {"pending": "shutdown", "secondsLeft": 1},
        {"pending": None, "secondsLeft": 0},
    ]


def test_rate_limit(ws, paired):
    for i in range(25):
        ws.send_json({"type": "action", "id": f"r{i}", "name": "volume.step", "args": {"delta": 0}})
    results = [wait_for(ws, "result") for _ in range(25)]
    assert [r["id"] for r in results] == [f"r{i}" for i in range(25)]
    assert all(r["ok"] for r in results[:20])
    assert {r["error"] for r in results[20:]} == {"rate_limited"}


def test_ping_and_junk(ws):
    ws.send_text("{")
    ws.send_bytes(b"x")
    ws.send_json({"type": "what"})
    ws.send_json({"type": "ping"})
    assert wait_for(ws, "pong") == {"type": "pong"}
    assert act(ws, "volume.mute", ident="x" * 40)["ok"]
    ws.send_json({"type": "action", "id": 5, "name": "volume.mute"})
    assert wait_for(ws, "result")["error"] == "bad_args"


def test_silent_connection_is_closed(paired, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.setattr("icedeck.server.SILENCE_TIMEOUT", 0.3)
    with paired.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": paired.token})
        with pytest.raises(WebSocketDisconnect):
            while True:
                ws.receive_json()


def test_config_broadcast(ws, paired):
    item = {"id": "a", "label": "A", "icon": "app", "target": {"type": "chromeTab"}}
    assert paired.put("/api/launchers", json={"launchers": [item]}).status_code == 200
    assert wait_for(ws, "config")["launchers"][0]["id"] == "a"


def test_no_audio_devices(paired, agent):
    agent.audio._submit(lambda backend, state: setattr(backend, "_state", AudioState())).result(5)
    for name in ("volume.mute", "mic.mute"):
        assert paired.post("/api/action", json={"name": name}).json()["error"] == "unavailable"
    assert agent.state()["volume"] == 0 and agent.state()["mic"] == {"available": False, "muted": False}


def test_media_timeline():
    assert timeline(0, 0, 0, 1, True) == (None, None)
    assert timeline(10, 0, 100, 5, True) == (15, 100)
    assert timeline(10, 0, 100, 5, False) == (10, 100)
    assert timeline(99, 0, 100, 5, True) == (100, 100)
    assert timeline(10, 0, 100, 1e10, True) == (10, 100)
    assert app_name("Spotify.exe", []) == "Spotify"
    assert app_name("SpotifyAB.SpotifyMusic_zpd!Spotify", [{"name": "Spotify", "appId": "SpotifyAB.SpotifyMusic_zpd!Spotify"}]) == "Spotify"
    assert app_name("Microsoft.ZuneMusic_8wek!X", []) == "ZuneMusic"


def test_parse_start_apps():
    text = '[{"Name":"b","AppID":"2"},{"Name":"A","AppID":"1"},{"Name":"A","AppID":"1"},{"Name":null,"AppID":"3"}]'
    assert parse_start_apps(text) == [{"name": "A", "appId": "1"}, {"name": "b", "appId": "2"}]
    assert parse_start_apps("") == []


def test_key_events():
    import ctypes

    events = keys.build(keys.PRESETS["snip"])
    assert ctypes.sizeof(keys._Input) == 40
    assert [(e.u.ki.wVk, e.u.ki.dwFlags & 2) for e in events] == [
        (0x5B, 0), (0x10, 0), (0x53, 0), (0x53, 2), (0x10, 2), (0x5B, 2)]
    assert ActionError("a", "b").code == "a"

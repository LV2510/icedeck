import os

import pytest
from fastapi.testclient import TestClient

from icedeck.agent import Agent
from icedeck.apps import AppList
from icedeck.audio import AudioService, AudioState, MemoryAudio
from icedeck.config import Store
from icedeck.power import PowerService
from icedeck.security import Pairing
from icedeck.server import create_app

APPS = [{"name": "Granola", "appId": "com.granola.app"}, {"name": "Notepad", "appId": "Notepad!App"}]
STATS = {
    "t": 1798450000000,
    "gpu": {"name": "Fake GPU", "usage": 34, "temp": 58, "vramUsed": 6.2, "vramTotal": 16.0},
    "cpu": {"usage": 18},
    "ram": {"used": 14.1, "total": 32.0},
    "wifi": {"connected": True, "signal": 72, "band": "5 GHz", "rate": 585},
    "net": {"down": 42.6, "up": 3.1},
}


@pytest.fixture(autouse=True)
def safe_environment(monkeypatch, tmp_path):
    """No test may touch the real PC or the real data folder."""
    monkeypatch.setenv("ICEDECK_DRY_RUN", "1")
    monkeypatch.setenv("ICEDECK_HOME", str(tmp_path / "home"))
    assert os.environ["ICEDECK_DRY_RUN"] == "1"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeStats:
    has_wifi = True

    def sample(self):
        return dict(STATS)

    def close(self):
        pass


class FakeMedia:
    available = True
    current = None

    def __init__(self):
        self.calls = []

    def start(self):
        pass

    stop = wait_ready = start

    async def control(self, what):
        self.calls.append(what)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def agent(tmp_path, clock):
    return Agent(
        Store(tmp_path / "home"),
        audio=AudioService(lambda: MemoryAudio(AudioState(46, False, True))),
        media=FakeMedia(),
        stats=FakeStats(),
        apps=AppList(lambda: list(APPS)),
        power=PowerService(),
        pairing=Pairing(clock),
    )


@pytest.fixture
def app(agent, tmp_path):
    return create_app(agent, tmp_path / "dist")


@pytest.fixture
def pc(app):
    """A browser on the PC itself. Also runs the app's startup and shutdown."""
    with TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 50000)) as client:
        yield client


@pytest.fixture
def ipad(app, pc):
    """An unpaired client elsewhere on the network, sharing the running app."""
    client = TestClient(app, base_url="http://192.168.1.20:8765", client=("192.168.1.50", 50000))
    client.headers["Host"] = "192.168.1.20:8765"  # TestClient ignores base_url for WebSockets
    client.portal = pc.portal
    return client


@pytest.fixture
def paired(pc, ipad):
    code = pc.post("/api/pair/code").json()["code"]
    reply = ipad.post("/api/pair", json={"code": code, "deviceName": "iPad"})
    assert reply.status_code == 200
    ipad.token = reply.json()["token"]
    ipad.device_id = reply.json()["deviceId"]
    ipad.headers["Authorization"] = f"Bearer {ipad.token}"
    return ipad

import json
import os

import pytest

from icedeck import pairpage
from icedeck.config import Store

FIXED = "424242"
WRONG = "424243"


def edit(store, **changes):
    """Change config.json as an editor would. None removes a key."""
    data = json.loads(store.path.read_text("utf-8"))
    for key, value in changes.items():
        data.pop(key, None)
        if value is not None:
            data[key] = value
    temp = store.path.with_suffix(".edit")
    temp.write_text(json.dumps(data), "utf-8")
    newer = store.path.stat().st_mtime_ns + 10**9  # always a visible change
    os.utime(temp, ns=(newer, newer))
    os.replace(temp, store.path)


@pytest.fixture
def fixed(pc, agent):
    edit(agent.store, pairingCode=FIXED)
    agent._check_config()


def try_code(client, code, name="iPad"):
    return client.post("/api/pair", json={"code": code, "deviceName": name})


def our_records(caplog, level):
    return [r.getMessage() for r in caplog.records if r.name.startswith("icedeck") and r.levelname == level]


def test_accepted_again_and_again(fixed, ipad, clock):
    assert try_code(ipad, FIXED).status_code == 200
    assert try_code(ipad, FIXED).status_code == 200
    clock.now += 100_000
    assert try_code(ipad, FIXED).status_code == 200


def test_random_code_is_rejected(pc, ipad, agent):
    code = pc.post("/api/pair/code").json()["code"]
    # Pick a fixed code that cannot equal the random one.
    edit(agent.store, pairingCode=FIXED if code != FIXED else WRONG)
    agent._check_config()
    assert try_code(ipad, code).json()["error"] == "bad_code"


def test_lockout_keeps_the_fixed_code(fixed, pc, ipad, clock):
    for _ in range(5):
        assert try_code(ipad, WRONG).status_code == 403
    reply = try_code(ipad, FIXED)
    assert (reply.status_code, reply.json()["error"], reply.json()["retryAfter"]) == (429, "locked", 60)
    assert pc.post("/api/pair/code").json()["code"] == FIXED  # asking for the code does not lift the lock
    clock.now += 59
    assert try_code(ipad, FIXED).status_code == 429
    clock.now += 1
    assert try_code(ipad, FIXED).status_code == 200


def test_asking_for_the_code_does_not_reset_the_count(fixed, pc, ipad):
    for _ in range(5):
        assert try_code(ipad, WRONG).status_code == 403
        pc.post("/api/pair/code")
        pc.get("/pair")
    assert try_code(ipad, FIXED).status_code == 429


@pytest.mark.parametrize("value", [
    987654, "98765", "9876543", "98765a", " 98765", "98765\n", "\u0661" * 6, "", None, True, ["987654"],
])
def test_invalid_values_are_ignored(tmp_path, caplog, value):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"port": 8799, "pairingCode": value}), "utf-8")
    store = Store(tmp_path)
    assert store.pairing_code is None and store.port == 8799
    (message,) = our_records(caplog, "ERROR")
    assert "pairingCode" in message and "9876" not in message
    assert not our_records(caplog, "WARNING")
    store.save()  # a typing mistake is left for the owner to correct
    assert json.loads(path.read_text("utf-8"))["pairingCode"] == value


def test_invalid_value_leaves_random_codes(pc, ipad, agent):
    edit(agent.store, pairingCode=424242)
    agent._check_config()
    body = pc.post("/api/pair/code").json()
    assert (body["expiresIn"], body["fixed"]) == (300, False)
    assert try_code(ipad, body["code"]).status_code == 200
    assert try_code(ipad, body["code"]).status_code == 403


def test_pairing_a_device_keeps_the_key(fixed, ipad, agent):
    assert try_code(ipad, FIXED).status_code == 200
    data = json.loads(agent.store.path.read_text("utf-8"))
    assert data["pairingCode"] == FIXED and len(data["devices"]) == 1
    assert Store(agent.store.folder).pairing_code == FIXED


def test_save_does_not_add_the_key(paired, agent):
    assert "pairingCode" not in json.loads(agent.store.path.read_text("utf-8"))


def test_hot_reload(pc, ipad, agent, caplog):
    assert pc.post("/api/pair/code").json()["fixed"] is False
    edit(agent.store, pairingCode=FIXED)
    agent._check_config()
    assert try_code(ipad, FIXED).status_code == 200
    edit(agent.store, pairingCode="123456")
    agent._check_config()
    assert try_code(ipad, FIXED).status_code == 403
    assert try_code(ipad, "123456").status_code == 200
    edit(agent.store, pairingCode=None)
    agent._check_config()
    body = pc.post("/api/pair/code").json()
    assert (body["expiresIn"], body["fixed"]) == (300, False)
    if body["code"] != "123456":
        assert try_code(ipad, "123456").status_code == 403


def test_one_warning_without_the_code(tmp_path, caplog):
    caplog.set_level("DEBUG")
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"pairingCode": FIXED}), "utf-8")
    store = Store(tmp_path)
    assert len(our_records(caplog, "WARNING")) == 1  # at start-up
    edit(store, port=8799)
    assert store.refresh() and len(our_records(caplog, "WARNING")) == 1  # nothing new
    edit(store, pairingCode=None)
    assert store.refresh() and len(our_records(caplog, "WARNING")) == 1
    edit(store, pairingCode=FIXED)
    assert store.refresh() and len(our_records(caplog, "WARNING")) == 2  # active again
    assert FIXED not in caplog.text


def test_code_endpoint(fixed, pc):
    body = pc.post("/api/pair/code").json()
    assert set(body) == {"code", "expiresIn", "fixed", "urls"}
    assert (body["code"], body["expiresIn"], body["fixed"]) == (FIXED, None, True)


def test_pair_page(fixed, pc):
    text = pc.get("/pair").text
    assert text.count(FIXED) == 1 and "Fixed code. It does not expire." in text
    assert "New code" not in text and 'id="new"' not in text and "pairingCode" in text


def test_pair_page_with_random_codes(pc):
    text = pc.get("/pair").text
    assert 'id="new"' in text and "press New code" in text
    assert "Fixed code" not in text and "pairingCode" not in text


def test_pair_page_escapes_the_code():
    text = pairpage.render("<b>&", None, [], [], "n")
    assert "&lt;b&gt;&amp;" in text and "<b>" not in text


def test_other_devices_cannot_see_or_set_it(fixed, ipad, agent):
    token = try_code(ipad, FIXED).json()["token"]
    ipad.headers["Authorization"] = f"Bearer {token}"
    for method, path in (("GET", "/pair"), ("POST", "/api/pair/code")):
        reply = ipad.request(method, path)
        assert (reply.status_code, reply.json()["error"]) == (403, "loopback_only") and FIXED not in reply.text
    assert ipad.put("/api/launchers", json={"launchers": [], "pairingCode": WRONG}).status_code == 200
    assert json.loads(agent.store.path.read_text("utf-8"))["pairingCode"] == FIXED
    assert agent.store.pairing_code == FIXED

import json
import socket

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from icedeck import security


def wrong(code):
    return f"{(int(code) + 1) % 10**6:06d}"


def new_code(pc):
    body = pc.post("/api/pair/code").json()
    assert set(body) == {"code", "expiresIn", "fixed", "urls"}
    assert body["expiresIn"] == 300 and body["fixed"] is False
    assert len(body["code"]) == 6
    return body["code"]


def try_code(client, code, name="iPad"):
    return client.post("/api/pair", json={"code": code, "deviceName": name})


# -- pairing --------------------------------------------------------------------


def test_pair_success_and_only_hash_is_stored(pc, ipad, agent):
    reply = try_code(ipad, new_code(pc))
    assert reply.status_code == 200
    body = reply.json()
    assert set(body) == {"token", "deviceId"} and len(body["token"]) >= 43
    text = agent.store.path.read_text("utf-8")
    assert body["token"] not in text and security.hash_token(body["token"]) in text


def test_code_is_single_use(pc, ipad):
    code = new_code(pc)
    assert try_code(ipad, code).status_code == 200
    reply = try_code(ipad, code)
    assert (reply.status_code, reply.json()["error"]) == (403, "bad_code")


def test_wrong_code(pc, ipad):
    reply = try_code(ipad, wrong(new_code(pc)))
    assert (reply.status_code, reply.json()["error"]) == (403, "bad_code")


def test_code_expires(pc, ipad, clock):
    code = new_code(pc)
    clock.now += 299
    assert pc.get("/pair").text.count(code) == 1
    clock.now += 1
    assert try_code(ipad, code).json()["error"] == "bad_code"


def test_lockout_after_five_attempts(pc, ipad, clock):
    code = new_code(pc)
    for _ in range(5):
        assert try_code(ipad, wrong(code)).status_code == 403
    reply = try_code(ipad, code)
    assert (reply.status_code, reply.json()["error"], reply.json()["retryAfter"]) == (429, "locked", 60)
    # A new code does not lift the lock.
    code2 = new_code(pc)
    assert try_code(ipad, code2).status_code == 429
    clock.now += 60
    assert try_code(ipad, code2).status_code == 200


def test_locked_code_is_discarded(pc, ipad, clock):
    code = new_code(pc)
    for _ in range(5):
        try_code(ipad, wrong(code))
    clock.now += 61
    assert try_code(ipad, code).json()["error"] == "bad_code"


@pytest.mark.parametrize("body", [
    {}, {"code": 123456, "deviceName": "x"}, {"code": "12345", "deviceName": "x"}, {"code": "123456"},
    {"code": "123456", "deviceName": " "}, {"code": "123456", "deviceName": "x" * 41},
    {"code": "\u0661" * 6, "deviceName": "x"}, [], "x",
])
def test_pair_bad_request(ipad, body):
    reply = ipad.post("/api/pair", json=body)
    assert (reply.status_code, reply.json()["error"]) == (400, "bad_request")


def test_broken_and_large_bodies(ipad):
    assert ipad.post("/api/pair", content=b"{").status_code == 400
    assert ipad.post("/api/pair", content=b"[" * 60000).status_code == 400
    assert ipad.post("/api/pair", content=b" " * 70000).status_code == 400


# -- tokens -----------------------------------------------------------------------


@pytest.mark.parametrize("method,path", [
    ("GET", "/api/launchers"), ("PUT", "/api/launchers"), ("GET", "/api/apps"),
    ("POST", "/api/action"), ("DELETE", "/api/devices/self"),
])
def test_rest_needs_token(ipad, method, path):
    for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Bearer "}, {"Authorization": "Basic x"}):
        reply = ipad.request(method, path, headers=headers)
        assert (reply.status_code, reply.json()["error"]) == (401, "unauthorized")


def test_unpair_self(paired, pc):
    assert paired.delete("/api/devices/self").status_code == 204
    assert paired.get("/api/launchers").status_code == 401
    assert pc.get("/api/devices").json() == {"devices": []}


def close_code(client, first=None, headers=None):
    with client.websocket_connect("/ws", headers=headers or {}) as ws:
        if first is not None:
            ws.send_text(first)
        with pytest.raises(WebSocketDisconnect) as caught:
            ws.receive_text()
    return caught.value.code


@pytest.mark.parametrize("first", [
    '{"type":"auth","token":"nope"}', '{"type":"auth"}', '{"type":"auth","token":5}', '{"type":"ping"}', "{", "[]",
])
def test_ws_unauthorized(ipad, first):
    assert close_code(ipad, first) == 4401


def test_ws_auth_timeout(ipad, monkeypatch):
    monkeypatch.setattr("icedeck.server.AUTH_TIMEOUT", 0.1)
    assert close_code(ipad) == 4408


def test_removed_device_is_disconnected(paired, pc):
    with paired.websocket_connect("/ws") as ws:
        ws.send_json({"type": "auth", "token": paired.token})
        assert ws.receive_json()["type"] == "hello"
        assert pc.delete(f"/api/devices/{paired.device_id}").status_code == 204
        with pytest.raises(WebSocketDisconnect) as caught:
            while True:
                ws.receive_json()
        assert caught.value.code == 4401
    assert pc.delete(f"/api/devices/{paired.device_id}").status_code == 404


# -- where requests come from --------------------------------------------------------


LOOPBACK_ONLY = [("GET", "/pair"), ("POST", "/api/pair/code"), ("GET", "/api/devices"), ("DELETE", "/api/devices/x")]


@pytest.mark.parametrize("method,path", LOOPBACK_ONLY)
def test_loopback_only(paired, pc, method, path):
    reply = paired.request(method, path)
    assert (reply.status_code, reply.json()["error"]) == (403, "loopback_only")
    # The remote client cannot claim to be local, and the PC must use a loopback name.
    assert paired.request(method, path, headers={"Host": "127.0.0.1:8765", "X-Forwarded-For": "127.0.0.1"}).status_code == 403
    reply = pc.request(method, path, headers={"Host": "192.168.1.20:8765"})
    assert reply.json()["error"] == "loopback_only"


def test_device_list(paired, pc):
    (device,) = pc.get("/api/devices").json()["devices"]
    assert set(device) == {"id", "name", "createdAt", "lastSeenAt"}
    assert device["id"] == paired.device_id and device["name"] == "iPad"


@pytest.mark.parametrize("host,ok", [
    ("192.168.1.20:8765", True), ("10.1.2.3", True), ("172.31.0.1", True), ("172.32.0.1", False),
    ("[::1]:8765", True), ("[fe80::1]:8765", True), ("[fd00::1]", True), ("localhost:8765", True),
    (socket.gethostname(), True), (socket.gethostname().lower() + ".local:8765", True),
    ("8.8.8.8", False), ("0.0.0.0", False), ("evil.example", False), ("localhost.evil.example", False),
    ("evil.example@127.0.0.1", False), ("", False),
])
def test_host_check(ipad, host, ok):
    assert security.host_allowed(host) is ok
    assert ipad.get("/api/health", headers={"Host": host}).status_code == (200 if ok else 403)


@pytest.mark.parametrize("origin,ok", [
    ("http://192.168.1.20:8765", True), ("http://192.168.1.20", False), ("http://192.168.1.20:9999", False),
    ("http://evil.example", False), ("null", False), ("file://", False), ("", False),
])
def test_origin_check(ipad, origin, ok):
    reply = ipad.post("/api/pair", json={}, headers={"Origin": origin})
    assert reply.status_code == (400 if ok else 403)
    assert ipad.get("/api/health", headers={"Origin": origin}).status_code == 200
    code = close_code(ipad, "{}", headers={"Origin": origin})
    assert code == (4401 if ok else 4403)


def test_origin_default_port():
    assert security.origin_allowed("http://10.0.0.1", "10.0.0.1:80")
    assert security.origin_allowed(None, "10.0.0.1")


def test_ws_host_check(ipad):
    assert close_code(ipad, headers={"Host": "evil.example"}) == 4403


@pytest.mark.parametrize("ip,ok", [
    ("127.0.0.1", True), ("::1", True), ("10.0.0.9", True), ("172.16.0.1", True), ("192.168.5.5", True),
    ("169.254.1.1", True), ("fe80::1", True), ("fd12::1", True), ("::ffff:192.168.1.2", True),
    ("8.8.8.8", False), ("100.64.0.1", False), ("::ffff:8.8.8.8", False), ("2001:db8::1", False), ("x", False),
])
def test_client_range(app, pc, ip, ok):
    assert security.is_local_ip(ip) is ok
    client = TestClient(app, base_url="http://192.168.1.20:8765", client=(ip, 1))
    client.portal = pc.portal
    assert client.get("/api/health").status_code == (200 if ok else 403)
    if not ok:
        with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws", headers={"Host": "192.168.1.20:8765"}):
            pass


def test_pair_page_escapes_names(pc, ipad):
    name = "</script><b>&\"'"
    assert try_code(ipad, new_code(pc), name).status_code == 200
    reply = pc.get("/pair")
    assert name not in reply.text and "</script><b>" not in reply.text
    assert "http://" + "fonts" not in reply.text and "nonce-" in reply.headers["content-security-policy"]
    start = reply.text.index('id="data"')
    data = reply.text[reply.text.index(">", start) + 1:]
    assert json.loads(data[:data.index("</script>")])["devices"][0]["name"] == name


def test_secrets_are_not_logged(pc, ipad, caplog):
    caplog.set_level("DEBUG")
    code = new_code(pc)
    token = try_code(ipad, code).json()["token"]
    ours = " ".join(r.getMessage() for r in caplog.records if r.name.startswith("icedeck"))
    assert "paired device" in ours and code not in ours and token not in ours


# -- web app ----------------------------------------------------------------------


def test_static(pc, ipad, tmp_path):
    assert "has not been built" in ipad.get("/").text
    assert ipad.get("/api/nope").json()["error"] == "not_found"
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<p>app</p>")
    (dist / "assets" / "a.js").write_text("1")
    (tmp_path / "secret.txt").write_text("secret")
    index = ipad.get("/")
    assert index.text == "<p>app</p>" and index.headers["cache-control"] == "no-cache"
    assert ipad.get("/assets/a.js").headers["content-type"].startswith("text/javascript")
    for path in ("/%2e%2e/secret.txt", "/..%5csecret.txt", "/assets/..%2f..%2fsecret.txt", "/C:%5cWindows%5cwin.ini"):
        reply = ipad.get(path)
        assert reply.status_code == 404 and "secret" not in reply.text

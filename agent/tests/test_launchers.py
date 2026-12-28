import copy
import json

import pytest

from icedeck import launchers
from icedeck.config import Store


def launcher(target, ident="one", **extra):
    return {"id": ident, "label": "One", "icon": "app", "target": target, **extra}


URL = {"type": "url", "url": "https://example.com/a?b=c"}


def put(client, items):
    return client.put("/api/launchers", json={"launchers": items})


def test_defaults(paired):
    items = paired.get("/api/launchers").json()["launchers"]
    assert [x["label"] for x in items] == ["Granola", "Spotify", "Chrome new tab", "Notion", "Calendar", "Screenshot"]
    assert items[0]["available"] is True and items[1]["available"] is False
    # The whole list can be sent back although Spotify is not installed.
    items[0]["label"] = "Notes"
    reply = put(paired, items)
    assert reply.status_code == 200 and reply.json()["launchers"][0]["label"] == "Notes"


@pytest.mark.parametrize("target", [
    {"type": "app", "appId": "Notepad!App"}, URL, {"type": "url", "url": "http://10.0.0.1:80/"},
    {"type": "chromeTab"}, *({"type": "keys", "preset": p} for p in
                             ("screenshot", "snip", "showDesktop", "taskView", "fileExplorer", "settings")),
])
def test_valid_targets(paired, agent, target):
    reply = put(paired, [launcher(target, available=False, junk=1)])
    assert reply.status_code == 200
    (saved,) = reply.json()["launchers"]
    assert set(saved) == {"id", "label", "icon", "target", "available"} and saved["target"] == target
    assert json.loads(agent.store.path.read_text("utf-8"))["launchers"][0]["target"] == target


@pytest.mark.parametrize("item", [
    launcher({"type": "app", "appId": "Missing!App"}), launcher({"type": "app"}),
    launcher({"type": "url", "url": "file:///c:/x"}), launcher({"type": "url", "url": "javascript:alert(1)"}),
    launcher({"type": "url", "url": "https://"}), launcher({"type": "url", "url": "https://a b"}),
    launcher({"type": "url", "url": "https://a/" + "x" * 2048}), launcher({"type": "url", "url": "https://[x"}),
    launcher({"type": "keys", "preset": "altF4"}), launcher({"type": "keys", "preset": []}),
    launcher({"type": "shell"}), launcher(None), None, 5,
    launcher(URL, ident="Bad Id"), launcher(URL, ident=""), launcher(URL, ident="a" * 41), launcher(URL, ident="a\n"),
    {**launcher(URL), "label": ""}, {**launcher(URL), "label": "x" * 21}, {**launcher(URL), "icon": "nope"},
    {**launcher(URL), "icon": []},
])
def test_bad_launchers(paired, item):
    before = paired.get("/api/launchers").json()
    reply = put(paired, [launcher(URL, ident="fine"), item])
    assert (reply.status_code, reply.json()["error"]) == (400, "bad_launcher")
    assert "[1]" in reply.json()["message"]
    assert paired.get("/api/launchers").json() == before


def test_limits_and_duplicates(paired):
    assert put(paired, [launcher(URL, ident=f"l{i}") for i in range(6)]).status_code == 200
    assert put(paired, [launcher(URL, ident=f"l{i}") for i in range(7)]).json()["error"] == "bad_launcher"
    assert "[1]" in put(paired, [launcher(URL), launcher(URL)]).json()["message"]
    assert put(paired, "x").json()["error"] == "bad_request"
    assert put(paired, []).json() == {"launchers": []}


def test_command_is_file_only(paired, agent):
    command = launcher({"type": "command", "path": r"C:\Windows\System32\where.exe", "args": ["/?"]}, ident="cmd")
    assert (put(paired, [command]).status_code, put(paired, [command]).json()["error"]) == (403, "file_only")
    assert put(paired, [launcher({"type": "command"})]).json()["error"] == "file_only"

    # Added by hand in the file while the agent runs.
    data = json.loads(agent.store.path.read_text("utf-8"))
    data["launchers"] = [command]
    agent.store.path.write_text(json.dumps(data), "utf-8")
    agent.store.refresh()
    kept = put(paired, [{**command, "label": "Renamed"}, launcher(URL)])
    assert kept.status_code == 200 and kept.json()["launchers"][0]["target"] == command["target"]
    for change in ({"path": r"C:\Windows\System32\cmd.exe"}, {"args": ["/c", "calc"]}):
        changed = copy.deepcopy(command)
        changed["target"].update(change)
        assert put(paired, [changed]).json()["error"] == "file_only"
    assert put(paired, [{**command, "id": "other"}]).json()["error"] == "file_only"


def test_apps(paired):
    assert paired.get("/api/apps").json() == {
        "apps": [{"name": "Granola", "appId": "com.granola.app"}, {"name": "Notepad", "appId": "Notepad!App"}]}


def test_store_survives_bad_file(tmp_path):
    (tmp_path / "config.json").write_text("{broken", "utf-8")
    store = Store(tmp_path)
    assert store.port == 8765 and store.launchers is None
    store.save()
    assert (tmp_path / "config.json.bak").read_text("utf-8") == "{broken"
    assert json.loads((tmp_path / "config.json").read_text("utf-8"))["port"] == 8765
    assert not list(tmp_path.glob("*.tmp"))


def test_launch_commands_have_no_shell(monkeypatch):
    """The real branch, with the process and shell calls replaced."""
    monkeypatch.delenv("ICEDECK_DRY_RUN")
    calls = []
    monkeypatch.setattr(launchers, "_spawn", lambda args, cwd=None: calls.append(args))
    monkeypatch.setattr(launchers.os, "startfile", lambda url: calls.append(url))
    monkeypatch.setattr(launchers.keys, "press", lambda combo: calls.append(combo))
    monkeypatch.setattr(launchers, "find_chrome", lambda: r"C:\chrome.exe")
    for target in ({"type": "app", "appId": "Notepad!App"}, URL, {"type": "chromeTab"},
                   {"type": "keys", "preset": "snip"}):
        launchers.run(launcher(target), {"Notepad!App"})
    assert calls[0][0].lower().endswith("explorer.exe") and calls[0][1:] == [r"shell:AppsFolder\Notepad!App"]
    assert calls[1:] == [URL["url"], [r"C:\chrome.exe", "chrome://newtab"], (0x5B, 0x10, 0x53)]

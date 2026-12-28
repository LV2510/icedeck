# IceDeck agent

The Windows program behind IceDeck. It reads live stats, carries out actions and serves the web app.
The contract with the web app is [docs/PROTOCOL.md](../docs/PROTOCOL.md).

## Run

Needs Windows 11 and Python 3.12 or newer. No admin rights.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1   # agent\.venv, the agent, and the web app if npm is present
powershell -ExecutionPolicy Bypass -File scripts\run.ps1     # extra arguments go to the agent
```

Keep the repository in a short path such as `C:\icedeck`. Windows limits paths to 260 characters, and
`setup.ps1` stops with a clear message when the folder is too deep. To keep the environment somewhere else, use
`setup.ps1 -VenvDir <folder>` and set `ICEDECK_VENV` to that folder for `run.ps1`.

| Command (inside the environment) | |
|---|---|
| `python -m icedeck` | Server and tray icon. Flags: `--host`, `--port`, `--no-tray`, `--open-pair` |
| `python -m icedeck pair` | Open the pairing page of the running agent |
| `python -m icedeck autostart enable\|disable\|status` | Start at sign-in (per-user Run key, no console window) |

`scripts\run.ps1` passes its arguments on, so `run.ps1 autostart enable` and `run.ps1 pair` work from any folder.
When you call Python yourself, use `python -P -m icedeck`: without `-P`, Python looks in the current folder first,
and a folder there named `icedeck` (the repository itself) hides the real package.

The first start opens the pairing page. Windows Firewall may ask once: allow private networks.
Windows needs "Let desktop apps access your location" to be on before it reveals Wi-Fi details.

## Environment variables

| Name | Meaning |
|---|---|
| `ICEDECK_DRY_RUN=1` | No side effects. Launch, power, media and browser opening are only logged; volume and mute change an in-memory copy. Stats are real. |
| `ICEDECK_HOME` | Data folder (default `%USERPROFILE%\.icedeck`): `config.json`, `icedeck.log` |
| `ICEDECK_WEB_DIR` | Built web app (default `web/dist` in this repository) |

## Command launchers

Edit `config.json`; the running agent picks the change up within a second.

```json
{"id": "backup", "label": "Backup", "icon": "bolt",
 "target": {"type": "command", "path": "C:\\Tools\\backup.exe", "args": ["--now"]}}
```

A file that cannot be read, or has invalid launchers, is copied to `config.json.bak` before it is replaced.

## Fixed pairing code

By default every pairing code is random and works once. To always use the same code, add this key to `config.json`:

```json
"pairingCode": "123456"
```

It must be 6 digits in quotes. The running agent picks it up within about a second; remove the key to return to one-time codes.
This is less safe: anyone on the network who learns or guesses the code can pair, and a removed device can pair again
with it. Changing or removing the code does not unpair devices. Five wrong tries still lock pairing for a minute.

## Test

```powershell
agent\.venv\Scripts\python -m pip install -e "agent[dev]"
agent\.venv\Scripts\python -m pytest agent
```

The tests force dry-run and a temporary data folder. For a manual run use
`--host 127.0.0.1 --port 8799 --no-tray` with `ICEDECK_DRY_RUN=1` and a temporary `ICEDECK_HOME`.

## Layout

| File in `icedeck/` | |
|---|---|
| `__main__.py` | Command line, logging, start-up |
| `server.py` | Client, Host and Origin checks, REST, WebSocket, static files |
| `agent.py` | Background loops, live connections, broadcasts |
| `actions.py` | Argument checks and dispatch |
| `security.py`, `config.py` | Pairing codes, tokens, rate limit; `config.json` |
| `launchers.py`, `apps.py`, `keys.py` | Launcher rules and execution, Start-menu list, SendInput |
| `stats.py`, `wifi.py` | GPU, CPU, RAM, network; Native Wifi API |
| `audio.py`, `media.py` | Each on its own thread: Core Audio, Windows media sessions |
| `power.py` | Lock, sleep, restart and shutdown countdown |
| `pairpage.py`, `network.py`, `tray.py`, `autostart.py` | Pair page, LAN addresses, tray icon, Run key |

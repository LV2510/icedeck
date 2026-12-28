# IceDeck protocol (v1)

IceDeck has two parts:

- **Agent**: a Python program on the Windows PC. It reads live stats, carries out actions, and serves the web app.
- **Web app**: a React app opened on an iPad and added to the home screen. It shows the stats and sends actions.

They talk over one HTTP port (default **8765**) on the local network: a WebSocket for the live stream and actions, and a few REST endpoints for pairing and configuration. All bodies are JSON (UTF-8). All field names are camelCase.

This document is the contract. If the agent and the web app disagree, this document wins.

## 1. Security model

1. **Local network only.** The agent rejects any client whose IP is not loopback, private (10/8, 172.16/12, 192.168/16, fc00::/7) or link-local.
2. **Host check.** The `Host` header must be an IP literal in those ranges, `localhost`, or the PC's own hostname (with or without `.local`). Anything else gets `403`. This blocks DNS rebinding.
3. **Origin check.** For the WebSocket handshake and every non-GET request, an `Origin` header, when present, must have the same host and port as the `Host` header. Otherwise `403` (WebSocket: close code `4403`).
4. **Pairing.** A device proves it is in the room by typing a 6-digit code that is only ever shown on the PC itself. It receives a long-lived random device token. The agent stores only the SHA-256 hash of each token. Codes are random and single-use, unless the PC's owner sets a fixed code in the config file (section 7). A fixed code is optional and weaker than one-time codes.
5. **Token on every call.** REST: `Authorization: Bearer <token>`. WebSocket: the first message. Tokens never go in URLs.
6. **Loopback-only admin.** Showing pairing codes and managing paired devices only works from the PC itself (client IP loopback and `Host` is `localhost` or `127.0.0.1`).
7. **No arbitrary commands over the network.** A paired device can only launch Start-menu apps from the list the agent offers, open http/https URLs, and trigger keyboard shortcuts from a fixed preset list. Free-form commands can only be defined by editing the config file on the PC.

## 2. REST endpoints

Errors use the HTTP status plus `{"error": "<code>", "message": "<human text>"}`.

### Public (no token)

| Method | Path | Result |
|---|---|---|
| GET | `/` and static assets | The web app. `index.html` is served with `Cache-Control: no-cache`. |
| GET | `/api/health` | `{"name": "icedeck", "version": "0.1.0"}` |
| POST | `/api/pair` | Exchange a pairing code for a token (below). |

`POST /api/pair` body: `{"code": "123456", "deviceName": "iPad"}` (`deviceName` 1 to 40 chars).

- `200` `{"token": "<43+ url-safe chars>", "deviceId": "<id>"}`
- `400` `bad_request`
- `403` `bad_code` (wrong, expired or already used)
- `429` `locked` with `"retryAfter": <seconds>`

A code is single-use and expires 5 minutes after it is shown. After 5 wrong attempts the current code is discarded and pairing is locked for 60 seconds.

With a fixed code (section 7), only that code is accepted. It does not expire and is not used up by pairing. Wrong attempts lock pairing in the same way, but the fixed code is kept and works again when the lock ends.

### Loopback only (no token, PC itself)

| Method | Path | Result |
|---|---|---|
| GET | `/pair` | HTML page: QR code and address for the iPad, the current pairing code, paired devices with a Remove button. |
| POST | `/api/pair/code` | New code: `{"code": "123456", "expiresIn": 300, "fixed": false, "urls": ["http://192.168.1.20:8765/"]}`. With a fixed code nothing is generated: the same object with that code, `"expiresIn": null` and `"fixed": true`. |
| GET | `/api/devices` | `{"devices": [{"id", "name", "createdAt", "lastSeenAt"}]}` |
| DELETE | `/api/devices/{id}` | `204`. Open connections of that device are closed with `4401`. |

From any non-loopback client these return `403 loopback_only`.

### Paired devices (Bearer token)

A missing or unknown token returns `401 unauthorized`.

| Method | Path | Result |
|---|---|---|
| GET | `/api/launchers` | `{"launchers": [Launcher...]}` |
| PUT | `/api/launchers` | Body `{"launchers": [Launcher...]}`. Validates, saves, broadcasts a `config` message. Returns the saved list. `400 bad_launcher` with the offending index in `message` on failure. |
| GET | `/api/apps` | `{"apps": [{"name": "Spotify", "appId": "..."}]}`: installed Start-menu apps, sorted by name. |
| POST | `/api/action` | Body `{"name", "args"}`. Same actions as the WebSocket. Returns `{"ok": true}` or `{"ok": false, "error", "message"}` (always HTTP 200 for a well-formed request). |
| DELETE | `/api/devices/self` | Unpairs the calling device. `204`. |

## 3. Launchers

At most **6** launchers. Order in the array is display order.

```json
{
  "id": "spotify",
  "label": "Spotify",
  "icon": "music",
  "target": { "type": "app", "appId": "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify" },
  "available": true
}
```

- `id`: 1 to 40 chars, `[a-z0-9-]`, unique in the list.
- `label`: 1 to 20 chars.
- `icon`: one of `waveform, music, tab, doc, calendar, capture, globe, folder, terminal, chat, mail, video, code, game, star, bolt, camera, note, cloud, app`.
- `available`: set by the agent in responses (for example `false` when the app is not installed). Ignored in requests.
- `target` is one of:

| type | fields | meaning |
|---|---|---|
| `app` | `appId` | Start a Start-menu app. `appId` must be in `/api/apps`. |
| `url` | `url` | Open an `http://` or `https://` URL (max 2048 chars) in the default browser. |
| `chromeTab` | none | Open a new tab in Google Chrome. |
| `keys` | `preset` | Press a shortcut. Presets: `screenshot` (Win+PrtSc), `snip` (Win+Shift+S), `showDesktop` (Win+D), `taskView` (Win+Tab), `fileExplorer` (Win+E), `settings` (Win+I). |
| `command` | `path`, `args` | Run a program. **File-only**: `PUT /api/launchers` rejects a new or changed `command` target with `403 file_only`; an existing one sent back unchanged is kept. |

Default list on first run: Granola (app), Spotify (app), Chrome new tab (`chromeTab`), Notion (url `https://www.notion.so`), Calendar (url `https://calendar.google.com`), Screenshot (keys `screenshot`). App IDs are looked up by name in the Start menu; if not found the launcher is kept with `available: false`.

## 4. WebSocket `/ws`

Text frames, one JSON object each, always with a `type`.

### Handshake

1. Client connects. The agent applies the client-IP, Host and Origin checks.
2. Client sends `{"type": "auth", "token": "<token>"}` within 5 seconds.
3. Agent replies with `hello`, or closes with `4401`.

Close codes: `4401` unauthorized (the client must delete its token and show the pairing screen), `4403` forbidden origin or host, `4408` no auth message in time.

### Agent to client

**`hello`** (once, right after auth):

```json
{
  "type": "hello",
  "version": "0.1.0",
  "host": "DESKTOP-PC",
  "deviceId": "d_8f2c",
  "capabilities": { "gpu": true, "wifi": true, "media": true, "mic": true },
  "launchers": [],
  "history": { "interval": 1000, "gpu": [], "cpu": [], "netDown": [], "netUp": [] },
  "stats": {},
  "state": {},
  "power": { "pending": null, "secondsLeft": 0 }
}
```

`history` arrays hold up to the last 60 samples, oldest first, in the same units as `stats`. `stats`, `state` and `power` are the latest values in the shapes below (without `type`).

**`stats`** (every 1000 ms):

```json
{
  "type": "stats",
  "t": 1798450000000,
  "gpu": { "name": "NVIDIA GeForce RTX 4070 Ti SUPER", "usage": 34, "temp": 58, "vramUsed": 6.2, "vramTotal": 16.0 },
  "cpu": { "usage": 18 },
  "ram": { "used": 14.1, "total": 32.0 },
  "wifi": { "connected": true, "signal": 72, "band": "5 GHz", "rate": 585 },
  "net": { "down": 42.6, "up": 3.1 }
}
```

| Field | Unit | Type |
|---|---|---|
| `t` | Unix time, milliseconds | integer |
| `gpu.usage`, `cpu.usage`, `wifi.signal` | percent 0 to 100 | integer |
| `gpu.temp` | degrees Celsius | integer |
| `gpu.vramUsed`, `gpu.vramTotal`, `ram.used`, `ram.total` | GiB, one decimal | number |
| `wifi.rate` | Mbps (receive link rate) | integer |
| `wifi.band` | `"2.4 GHz"`, `"5 GHz"`, `"6 GHz"` or `null` | string or null |
| `net.down`, `net.up` | megabits per second, one decimal | number |

`gpu` is `null` when no supported GPU is found. `wifi` is `{"connected": false}` when there is no Wi-Fi connection (the other wifi fields are then absent).

**`state`** (whenever something changes, and at least every 5 s):

```json
{
  "type": "state",
  "volume": 46,
  "muted": false,
  "mic": { "available": true, "muted": true },
  "media": { "title": "Glacier Lines", "artist": "Northern Static", "playing": true, "position": 83.0, "duration": 218.0, "app": "Spotify" }
}
```

`volume` is an integer 0 to 100. `media` is `null` when nothing is playing or paused in any app. `position` and `duration` are seconds, or `null` when the app does not report them; the client advances `position` locally while `playing` is true.

**`config`** (after the launcher list changes): `{"type": "config", "launchers": [Launcher...]}`

**`power`** (when a restart or shutdown is scheduled, each second while it counts down, and when it is cancelled):
`{"type": "power", "pending": "restart" | "shutdown" | null, "secondsLeft": 7}`

**`result`** (reply to an `action`): `{"type": "result", "id": "a17", "ok": true}` or `{"type": "result", "id": "a17", "ok": false, "error": "unavailable", "message": "Spotify is not installed"}`

**`pong`**: reply to `ping`.

### Client to agent

**`action`**: `{"type": "action", "id": "a17", "name": "volume.step", "args": {"delta": 5}}`. `id` is any client-chosen string up to 40 chars, echoed in the `result`. `args` may be omitted when empty.

**`ping`**: `{"type": "ping"}` every 10 s. The agent closes a connection that has been silent for 30 s.

Limit: 20 actions per second per connection; excess actions get `ok: false, error: "rate_limited"`.

## 5. Actions

| name | args | effect |
|---|---|---|
| `volume.set` | `{"level": 0..100}` | Set master volume. |
| `volume.step` | `{"delta": -100..100}` | Change master volume, clamped to 0..100. |
| `volume.mute` | `{"on": bool}` optional | Set speaker mute; toggles when `on` is omitted. |
| `mic.mute` | `{"on": bool}` optional | Set default microphone mute; toggles when omitted. |
| `media.playPause` | none | Play or pause the current media session. |
| `media.next` | none | Next track. |
| `media.previous` | none | Previous track. |
| `launch` | `{"id": "<launcher id>"}` | Run that launcher. |
| `power.lock` | none | Lock the PC. |
| `power.sleep` | `{"confirm": true}` | Put the PC to sleep. |
| `power.restart` | `{"confirm": true}` | Restart in 10 seconds; broadcasts `power`. |
| `power.shutdown` | `{"confirm": true}` | Shut down in 10 seconds; broadcasts `power`. |
| `power.cancel` | none | Cancel a pending restart or shutdown. |

Error codes: `unknown_action`, `bad_args`, `not_confirmed` (a power action without `confirm: true`), `not_found` (unknown launcher id), `unavailable` (the hardware or app is missing), `rate_limited`, `failed` (anything else; details in `message`).

After any action that changes audio or media, the agent sends a fresh `state` promptly (within about 300 ms) so the UI can confirm.

## 6. Dry-run mode

With the environment variable `ICEDECK_DRY_RUN=1` the agent executes no side effects: launch and power actions are only logged, and volume, mute and mic changes are applied to an in-memory copy of the audio state (seeded from the real values) that is then reported in `state`. Media transport actions are logged and return `ok`. Stats are always real. This is the mode used for development and automated tests.

## 7. Files and settings

- Agent data lives in `%USERPROFILE%\.icedeck\` (override with `ICEDECK_HOME`): `config.json` holds the port, launchers and paired devices (token hashes only).
- `config.json` may also hold `"pairingCode": "123456"`, a fixed pairing code: a string of exactly 6 digits. Any other value is ignored and logged. It is optional, can only be set by editing the file (no endpoint sets it, and only the loopback-only pairing routes show it), and applies within about a second without a restart. It is weaker than one-time codes: anyone on the network who learns or guesses it can pair until it is changed or removed.
- Client-side settings (temperature thresholds, volume step, device name) live in the web app's `localStorage`, next to the device token.

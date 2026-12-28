# IceDeck

Turn an iPad into an always-on control deck for a Windows PC: live stats on the left, controls on the right.

![IceDeck on an iPad in landscape](docs/screenshot.png)

IceDeck is two small programs that talk over your home network:

- an **agent** on the PC (Python) that reads the stats and carries out the actions;
- a **web app** (React) that you open once in Safari on the iPad and add to the home screen. It then runs full-screen like a native app. There is nothing to install from the App Store and no Mac is needed.

## What it does

| | |
|---|---|
| **Stats** | GPU usage, GPU temperature, VRAM, CPU, RAM, Wi-Fi strength, network up and down, with 60-second graphs |
| **Sound** | Volume, speaker mute, microphone mute |
| **Media** | Now playing, play/pause, next, previous (Spotify and any other app that reports to Windows) |
| **Launchers** | Six buttons you edit on the iPad: Start-menu apps, websites, a new Chrome tab, keyboard shortcuts |
| **Power** | Lock, sleep, restart, shut down. The last three need a one-second hold; restart and shut down count down ten seconds with a Cancel button |

## Requirements

- Windows 11 (Windows 10 should work but is untested), with [Python 3.12+](https://www.python.org/downloads/) and [Node.js 22+](https://nodejs.org/) (Node is only used once, to build the web app)
- An iPad (or any tablet with a modern browser) on the same network as the PC
- GPU stats need an NVIDIA card. Without one those tiles show a dash and everything else works.

## Install

Put the folder somewhere with a short path, such as `C:\icedeck`. Windows limits paths to 260 characters and Python's installer needs most of them.

```powershell
git clone https://github.com/LV2510/icedeck.git C:\icedeck
cd C:\icedeck
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
powershell -ExecutionPolicy Bypass -File scripts\run.ps1
```

No admin rights are needed. On the first start:

1. **Windows Firewall** asks whether to allow Python. Allow it on **private networks** only.
2. The **pairing page** opens in your browser on the PC, with a QR code and a 6-digit code.
3. On the iPad, scan the QR code and open the address in Safari.
4. Tap **Share**, then **Add to Home Screen**. Open IceDeck from the new icon.
5. Type the 6-digit code. Pair from the home-screen icon, not from the Safari tab: iOS gives each its own storage.

To keep the iPad awake while docked, set **Settings > Display & Brightness > Auto-Lock** to **Never**.

To start IceDeck every time you sign in to Windows:

```powershell
powershell -ExecutionPolicy Bypass -File C:\icedeck\scripts\run.ps1 autostart enable
```

A tray icon gives you **Pair a device**, **Open IceDeck** and **Quit**.

## Security

IceDeck can lock and shut down your PC, so it is built to stay inside your home network.

- It only answers devices on the local network, and only under the PC's own address.
- A device must be paired with a 6-digit code that is shown only on the PC itself. Codes are single-use, expire after five minutes, and lock for a minute after five wrong tries.
- You can set a permanent pairing code in `config.json` instead ([how](agent/README.md#fixed-pairing-code)). It is less safe: anyone on your network who learns or guesses it can pair and control the PC. Prefer the one-time codes.
- Paired devices hold a random token; the PC stores only its hash. Remove a device at any time from the pairing page.
- A paired device cannot run arbitrary programs. From the iPad you can only pick apps from the Start menu, http/https addresses, and a fixed list of shortcuts. Free-form commands can only be added by editing `config.json` on the PC ([how](agent/README.md#command-launchers)).
- Traffic is plain HTTP inside your network. Do not forward the port to the internet, and do not use IceDeck on a network you do not trust.

The full rules are in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Limits

- It works while the PC is on and both devices are on the same network.
- After **Lock**, you unlock at the PC.
- CPU temperature is not shown. Windows only exposes it to programs running as administrator with a hardware driver, which IceDeck avoids.
- Windows hides Wi-Fi details unless **Settings > Privacy & security > Location > Let desktop apps access your location** is on.
- The layout is designed for a 1080 x 810 screen (10.2-inch iPad in landscape) and scales to fit anything else.

## Try it without a PC agent

Build the web app and open it with `?demo` for simulated data:

```powershell
cd web
npm ci
npm run build
npm run preview
```

Then open the address it prints with `/?demo` added.

## Development

- [docs/PROTOCOL.md](docs/PROTOCOL.md): the contract between the agent and the web app
- [agent/README.md](agent/README.md): the Python agent, dry-run mode, tests
- [web/README.md](web/README.md): the web app, demo mode, tests
- [docs/design/monolith-v2.html](docs/design/monolith-v2.html): the design the app is built from

Set `ICEDECK_DRY_RUN=1` while developing: the agent then logs launch and power actions without carrying them out.

## Licence

[MIT](LICENSE)

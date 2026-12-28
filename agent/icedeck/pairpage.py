"""The /pair page, shown only on the PC itself."""

import json
from html import escape

import segno

_CSS = """
:root{--bg:#070B11;--fill:#15212D;--line:#1B2733;--text:#E9F2F8;--soft:#A9BBCA;--mute:#7F94A6;--ice:#A5DCF7;--ink:#07131C;--danger:#F0827C}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--text);font:16px/1.45 -apple-system,"Segoe UI Variable Text","Segoe UI",sans-serif;padding:48px 24px}
main{max-width:880px;margin:0 auto}
h1{font-size:28px;font-weight:500;letter-spacing:-.01em}
h2{font-size:14px;font-weight:400;color:var(--mute);margin-bottom:12px}
.top{display:grid;grid-template-columns:264px 1fr;gap:48px;margin:36px 0 40px;align-items:start}
.qr{background:var(--ice);border-radius:20px;padding:30px;line-height:0}
.qr svg{width:100%;height:auto}
.code{font-size:88px;line-height:1.05;font-weight:350;letter-spacing:.04em;font-variant-numeric:tabular-nums;color:var(--ice);user-select:all}
.code.old{color:var(--mute);text-decoration:line-through}
.row{display:flex;align-items:center;gap:20px;margin-top:14px;color:var(--soft);min-height:44px}
button{font:inherit;color:var(--text);background:var(--fill);border:0;border-radius:12px;min-height:44px;padding:0 20px;cursor:pointer}
button:hover{background:#1C2B3A}
button:focus-visible{outline:2px solid var(--ice);outline-offset:2px}
ol{list-style:none;counter-reset:n;margin-top:28px}
ol li{counter-increment:n;padding:6px 0 6px 32px;position:relative;color:var(--soft)}
ol li::before{content:counter(n);position:absolute;left:0;color:var(--ice)}
.addr{margin-top:16px;font-size:15px;line-height:1.6;user-select:all;overflow-wrap:anywhere}
.addr+.addr{margin-top:0;color:var(--mute)}
section{border-top:1px solid var(--line);padding-top:24px}
.dev{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:8px 0}
.dev small{display:block;color:var(--mute);font-size:14px}
.dev button{color:var(--danger)}
.none,.note{color:var(--mute)}
.note{font-size:14px;margin-top:20px}
@media(max-width:720px){.top{grid-template-columns:1fr;gap:28px}.qr{max-width:264px}.code{font-size:64px}}
"""

_JS = """
const $ = id => document.getElementById(id);
const data = JSON.parse($('data').textContent);
let ends = Date.now() + data.expiresIn * 1000, live = true, known = new Set(data.devices.map(d => d.id));

function tick() {
  if (data.fixed || !live) return;
  const left = Math.max(0, Math.ceil((ends - Date.now()) / 1000));
  if (left === 0) return retire('This code has expired.');
  $('left').textContent = 'Expires in ' + Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0');
}
function retire(text) {
  live = false;
  $('code').classList.add('old');
  $('left').textContent = text;
}
function draw(devices) {
  const box = $('devices');
  box.replaceChildren();
  if (!devices.length) {
    const p = document.createElement('p');
    p.className = 'none';
    p.textContent = 'No device is paired yet.';
    box.append(p);
  }
  for (const d of devices) {
    const row = document.createElement('div'), name = document.createElement('div');
    const seen = document.createElement('small'), remove = document.createElement('button');
    row.className = 'dev';
    name.textContent = d.name;
    seen.textContent = 'Last seen ' + new Date(d.lastSeenAt).toLocaleString();
    name.append(seen);
    remove.textContent = 'Remove';
    remove.setAttribute('aria-label', 'Remove ' + d.name);
    remove.onclick = async () => {
      if (!confirm('Remove ' + d.name + '? It will need ' + (data.fixed ? 'the' : 'a new') + ' code to connect again.')) return;
      await fetch('/api/devices/' + encodeURIComponent(d.id), {method: 'DELETE'}).catch(() => {});
      refresh();
    };
    row.append(name, remove);
    box.append(row);
  }
}
let last = '';
async function refresh() {
  try {
    const reply = await fetch('/api/devices', {cache: 'no-store'});
    if (!reply.ok) return;
    const devices = (await reply.json()).devices, text = JSON.stringify(devices);
    if (text === last) return;
    last = text;
    const added = devices.find(d => !known.has(d.id));
    if (added && data.fixed) $('left').textContent = added.name + ' is paired.';
    else if (added) retire(added.name + ' is paired.');
    known = new Set(devices.map(d => d.id));
    draw(devices);
  } catch (e) { /* the agent is restarting; try again on the next round */ }
}
if (!data.fixed) $('new').onclick = async () => {
  try {
    const reply = await fetch('/api/pair/code', {method: 'POST'});
    if (!reply.ok) throw 0;
    const body = await reply.json();
    if (body.fixed) return location.reload();
    ends = Date.now() + body.expiresIn * 1000;
    live = true;
    $('code').textContent = body.code;
    $('code').classList.remove('old');
    tick();
  } catch (e) { $('left').textContent = 'IceDeck is not answering. Is it still running?'; }
};
draw(data.devices);
tick();
setInterval(tick, 500);
setInterval(refresh, 2000);
"""


def _script_json(value) -> str:
    """JSON that is safe inside a <script> element."""
    text = json.dumps(value)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render(code: str, expires_in: int | None, urls: list[str], devices: list[dict], nonce: str) -> str:
    """The page. `expires_in` is None for a fixed code."""
    fixed = expires_in is None
    if urls:
        qr = segno.make(urls[0], error="m").svg_inline(scale=6, border=0, dark="#070B11", omitsize=True)
        address = f'<div class="qr">{qr}</div>' + "".join(f'<p class="addr">{escape(u)}</p>' for u in urls)
    else:
        address = '<p class="none">This PC has no local network address. Connect it to your network and reload.</p>'
    if fixed:
        status = '<span id="left" role="status">Fixed code. It does not expire.</span>'
        retry = "wait a minute and try again"
        source = ('\n<p class="note">The code is set by pairingCode in config.json. '
                  "To return to one-time codes, remove it there and reload this page.</p>")
    else:
        status = '<button id="new" type="button">New code</button><span id="left" role="status"></span>'
        retry, source = "wait a minute and press New code", ""
    data = _script_json({"expiresIn": expires_in, "fixed": fixed, "devices": devices})
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Pair a device · IceDeck</title>
<style nonce="{escape(nonce)}">{_CSS}</style>
</head>
<body>
<main>
<h1>Pair your iPad</h1>
<div class="top">
<div>{address}</div>
<div>
<h2>Pairing code</h2>
<div class="code" id="code">{escape(code)}</div>
<div class="row">{status}</div>
<ol>
<li>Scan the QR code with the iPad camera and open the address in Safari.</li>
<li>Tap Share, then Add to Home Screen, and open IceDeck from there.</li>
<li>Type the pairing code.</li>
</ol>
<p class="note">After 5 wrong codes, {retry}. The iPad and this PC must be on the same network.</p>{source}
</div>
</div>
<section>
<h2>Paired devices</h2>
<div id="devices"></div>
</section>
</main>
<script type="application/json" id="data" nonce="{escape(nonce)}">{data}</script>
<script nonce="{escape(nonce)}">{_JS}</script>
</body>
</html>
"""

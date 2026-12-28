import {
  ICONS, PRESETS,
  type ActionResult, type AppEntry, type AudioState, type History, type IconName, type Launcher,
  type Power, type Preset, type Sample, type ServerMessage, type Stats, type Target,
} from './types';

// Everything from the network is checked here once, so the rest of the app
// can rely on the types. A bad or missing field becomes null, never NaN.

type Obj = Record<string, unknown>;

const isObj = (v: unknown): v is Obj => typeof v === 'object' && v !== null && !Array.isArray(v);
const obj = (v: unknown): Obj => (isObj(v) ? v : {});
const str = (v: unknown): string => (typeof v === 'string' ? v : '');
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const pct = (v: unknown): number | null => {
  const n = num(v);
  return n === null ? null : Math.round(Math.min(100, Math.max(0, n)));
};
const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : []);

export const HISTORY_LENGTH = 60;

export function parseStats(v: unknown): Stats {
  const s = obj(v);
  const ram = obj(s.ram);
  const used = num(ram.used);
  const total = num(ram.total);
  const net = obj(s.net);
  const down = num(net.down);
  const up = num(net.up);
  return {
    gpu: isObj(s.gpu)
      ? {
          name: str(s.gpu.name),
          usage: pct(s.gpu.usage),
          temp: num(s.gpu.temp),
          vramUsed: num(s.gpu.vramUsed),
          vramTotal: num(s.gpu.vramTotal),
        }
      : null,
    cpu: pct(obj(s.cpu).usage),
    ram: used !== null && total !== null && total > 0 ? { used, total } : null,
    wifi: isObj(s.wifi)
      ? {
          connected: s.wifi.connected === true,
          signal: pct(s.wifi.signal),
          band: str(s.wifi.band) || null,
          rate: num(s.wifi.rate),
        }
      : null,
    net: down !== null && up !== null ? { down, up } : null,
  };
}

export function parseState(v: unknown): AudioState {
  const s = obj(v);
  const mic = obj(s.mic);
  const media = isObj(s.media) ? s.media : null;
  return {
    volume: pct(s.volume),
    muted: s.muted === true,
    mic: { available: mic.available === true, muted: mic.muted === true },
    media: media && {
      title: str(media.title),
      artist: str(media.artist),
      playing: media.playing === true,
      position: num(media.position),
      duration: num(media.duration),
    },
  };
}

export function parsePower(v: unknown): Power {
  const p = obj(v);
  const pending = p.pending === 'restart' || p.pending === 'shutdown' ? p.pending : null;
  return { pending, secondsLeft: Math.max(0, Math.round(num(p.secondsLeft) ?? 0)) };
}

function parseTarget(v: unknown): Target | null {
  const t = obj(v);
  switch (t.type) {
    case 'app':
      return { type: 'app', appId: str(t.appId) };
    case 'url':
      return { type: 'url', url: str(t.url) };
    case 'chromeTab':
      return { type: 'chromeTab' };
    case 'keys':
      return PRESETS.some((p) => p.id === t.preset) ? { type: 'keys', preset: t.preset as Preset } : null;
    case 'command':
      return { ...t, type: 'command' };
    default:
      return null;
  }
}

export function parseLaunchers(v: unknown): Launcher[] {
  return list(v).flatMap((raw): Launcher[] => {
    const l = obj(raw);
    const id = str(l.id);
    const target = parseTarget(l.target);
    if (!id || !target) return [];
    const icon = ICONS.includes(l.icon as IconName) ? (l.icon as IconName) : 'app';
    return [{ id, label: str(l.label), icon, target, available: l.available !== false }];
  });
}

export function parseApps(v: unknown): AppEntry[] {
  return list(obj(v).apps).flatMap((raw): AppEntry[] => {
    const a = obj(raw);
    const name = str(a.name);
    const appId = str(a.appId);
    return name && appId ? [{ name, appId }] : [];
  });
}

const samples = (v: unknown): Sample[] => list(v).slice(-HISTORY_LENGTH).map(num);

function parseHistory(v: unknown): History {
  const h = obj(v);
  return { gpu: samples(h.gpu), cpu: samples(h.cpu), netDown: samples(h.netDown), netUp: samples(h.netUp) };
}

export function parseResult(v: unknown): ActionResult {
  const r = obj(v);
  if (r.ok === true) return { ok: true };
  return { ok: false, error: str(r.error) || 'failed', message: str(r.message) || 'The PC could not do that.' };
}

/** Parses one WebSocket text frame. Unknown or malformed messages give null. */
export function parseMessage(frame: unknown): ServerMessage | null {
  if (typeof frame !== 'string') return null;
  let raw: unknown;
  try {
    raw = JSON.parse(frame);
  } catch {
    return null;
  }
  if (!isObj(raw)) return null;
  switch (raw.type) {
    case 'hello':
      return {
        type: 'hello',
        version: str(raw.version),
        host: str(raw.host),
        launchers: parseLaunchers(raw.launchers),
        history: parseHistory(raw.history),
        stats: parseStats(raw.stats),
        state: parseState(raw.state),
        power: parsePower(raw.power),
      };
    case 'stats':
      return { type: 'stats', stats: parseStats(raw) };
    case 'state':
      return { type: 'state', state: parseState(raw) };
    case 'config':
      return { type: 'config', launchers: parseLaunchers(raw.launchers) };
    case 'power':
      return { type: 'power', power: parsePower(raw) };
    case 'result':
      return { type: 'result', id: str(raw.id), result: parseResult(raw) };
    case 'pong':
      return { type: 'pong' };
    default:
      return null;
  }
}

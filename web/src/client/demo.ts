import { listError } from '../protocol/launchers';
import { pairError, type PairResult } from '../protocol/pairing';
import { parseMessage } from '../protocol/parse';
import type { ActionName, ActionResult, AppEntry, Launcher, StreamMessage } from '../protocol/types';
import type { Client, ClientEvents } from './client';

// An in-browser stand-in for the agent, used with ?demo. It produces the wire
// format and runs it through the real parser, so the UI sees no difference.

/** Spreads a short list of points over 60 samples. */
function stretch(points: number[]): number[] {
  return Array.from({ length: 60 }, (_, i) => {
    const x = (i / 59) * (points.length - 1);
    const left = Math.min(points.length - 2, Math.floor(x));
    const a = points[left]!;
    return Math.round((a + (points[left + 1]! - a) * (x - left)) * 10) / 10;
  });
}

const GPU = [12, 15, 13, 18, 24, 21, 28, 26, 38, 55, 68, 74, 66, 71, 58, 49, 52, 41, 36, 39, 30, 27, 33, 31, 34];
const CPU = [12, 14, 11, 16, 13, 15, 12, 17, 14, 11, 16, 13, 9, 14, 11, 16, 30, 22, 13, 17, 26, 15, 12, 18];
const DOWN = [8, 12, 10, 22, 30, 26, 18, 34, 47, 52, 44, 31, 25, 36, 41, 38, 42.6];
const UP = [1.5, 2, 1.8, 4, 3, 2.5, 5, 6, 4, 3, 3.5, 2.6, 4.4, 5.2, 3.8, 2.9, 3.1];

const TRACKS = [
  { title: 'Glacier Lines', artist: 'Northern Static', duration: 218 },
  { title: 'Slow Aurora over the Long White Harbour', artist: 'The Meltwater Orchestra', duration: 254 },
  { title: 'Blue Hour', artist: 'Kestrel & Pine', duration: 187 },
];

const APPS = [
  'Calculator', 'Clock', 'Discord', 'Excel', 'Figma', 'File Explorer', 'Firefox', 'Google Chrome', 'Granola',
  'Linear', 'Notepad', 'Notion', 'OBS Studio', 'Outlook', 'Paint', 'Photos', 'PowerPoint', 'Slack',
  'Snipping Tool', 'Spotify', 'Steam', 'Terminal', 'Visual Studio Code', 'VLC media player', 'Word', 'Zoom',
].map((name): AppEntry => ({ name, appId: `demo.${name.replace(/\W/g, '')}` }));

const app = (name: string) => ({ type: 'app' as const, appId: `demo.${name}` });
const LAUNCHERS: Launcher[] = [
  { id: 'granola', label: 'Granola', icon: 'waveform', target: app('Granola'), available: true },
  { id: 'spotify', label: 'Spotify', icon: 'music', target: app('Spotify'), available: true },
  { id: 'chrome-tab', label: 'Chrome new tab', icon: 'tab', target: { type: 'chromeTab' }, available: true },
  { id: 'notion', label: 'Notion', icon: 'doc', target: { type: 'url', url: 'https://www.notion.so' }, available: true },
  { id: 'calendar', label: 'Calendar', icon: 'calendar', target: { type: 'url', url: 'https://calendar.google.com' }, available: true },
  { id: 'screenshot', label: 'Screenshot', icon: 'capture', target: { type: 'keys', preset: 'screenshot' }, available: true },
];

const wait = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const round1 = (v: number) => Math.round(v * 10) / 10;
/** One step of a random walk that is pulled back towards `home`. */
const drift = (v: number, home: number, step: number, lo: number, hi: number) =>
  clamp(v + (home - v) * 0.12 + (Math.random() - 0.5) * step, lo, hi);

export class DemoClient implements Client {
  private events: ClientEvents | null = null;
  private timers: ReturnType<typeof setInterval>[] = [];
  private paired = true;
  private launchers = LAUNCHERS;
  private s = { gpu: 34, temp: 58, vram: 6.2, cpu: 18, ram: 14.1, signal: 72, down: 42.6, up: 3.1 };
  private audio = { volume: 46, muted: false, micMuted: true };
  private track = 0;
  private playing = true;
  private position = 83;
  private pending: 'restart' | 'shutdown' | null = null;
  private secondsLeft = 0;
  private wrongCodes = 0;

  isPaired(): boolean {
    return this.paired;
  }

  connect(events: ClientEvents): void {
    this.disconnect();
    this.events = events;
    events.onLink('connecting');
    this.send({
      type: 'hello',
      version: '0.1.0',
      host: 'PC',
      deviceId: 'd_demo',
      capabilities: { gpu: true, wifi: true, media: true, mic: true },
      launchers: this.launchers,
      history: { interval: 1000, gpu: stretch(GPU), cpu: stretch(CPU), netDown: stretch(DOWN), netUp: stretch(UP) },
      stats: this.stats(),
      state: this.state(),
      power: { pending: null, secondsLeft: 0 },
    });
    events.onLink('online');
    let ticks = 0;
    this.timers = [
      setInterval(() => {
        this.tick();
        if (++ticks % 5 === 0) this.sendState();
      }, 1000),
    ];
  }

  disconnect(): void {
    this.timers.forEach(clearInterval);
    this.timers = [];
    this.events = null;
    this.pending = null;
  }

  async action(name: ActionName, args: Record<string, unknown> = {}): Promise<ActionResult> {
    await wait(60);
    const audio = this.audio;
    const fail = (error: string, message: string): ActionResult => ({ ok: false, error, message });
    switch (name) {
      case 'volume.set':
        audio.volume = clamp(Number(args.level), 0, 100);
        break;
      case 'volume.step':
        audio.volume = clamp(audio.volume + Number(args.delta), 0, 100);
        break;
      case 'volume.mute':
        audio.muted = typeof args.on === 'boolean' ? args.on : !audio.muted;
        break;
      case 'mic.mute':
        audio.micMuted = typeof args.on === 'boolean' ? args.on : !audio.micMuted;
        break;
      case 'media.playPause':
        this.playing = !this.playing;
        break;
      case 'media.next':
      case 'media.previous':
        this.skip(name === 'media.next' ? 1 : -1);
        break;
      case 'launch': {
        const launcher = this.launchers.find((l) => l.id === args.id);
        if (!launcher) return fail('not_found', 'That launcher no longer exists');
        if (!launcher.available) return fail('unavailable', `${launcher.label} is not installed`);
        return { ok: true };
      }
      case 'power.lock':
        return { ok: true };
      case 'power.sleep':
      case 'power.restart':
      case 'power.shutdown':
        if (args.confirm !== true) return fail('not_confirmed', 'This needs confirmation');
        if (name !== 'power.sleep') {
          this.pending = name === 'power.restart' ? 'restart' : 'shutdown';
          this.secondsLeft = 10;
          this.sendPower();
        }
        return { ok: true };
      case 'power.cancel':
        this.pending = null;
        this.sendPower();
        return { ok: true };
    }
    setTimeout(() => this.sendState(), 120);
    return { ok: true };
  }

  /** Any code works, except 000000 (wrong; five of them lock pairing). */
  async pair(code: string): Promise<PairResult> {
    await wait(300);
    if (code === '000000') {
      this.wrongCodes++;
      const locked = this.wrongCodes >= 5;
      if (locked) this.wrongCodes = 0;
      return { ok: false, error: locked ? pairError(429, 'locked', 60) : pairError(403, 'bad_code') };
    }
    this.paired = true;
    return { ok: true };
  }

  async forget(): Promise<boolean> {
    await wait(150);
    this.disconnect();
    this.paired = false;
    return true;
  }

  async getApps(): Promise<AppEntry[]> {
    await wait(250);
    return APPS;
  }

  async putLaunchers(launchers: readonly Launcher[]): Promise<Launcher[]> {
    await wait(200);
    const error = listError(launchers);
    if (error) throw new Error(`Launcher ${error.index}: ${error.message}`);
    this.launchers = launchers.map((l) => ({ ...l }));
    this.send({ type: 'config', launchers: this.launchers });
    return this.launchers;
  }

  // --- Simulation

  private send(message: object): void {
    const parsed = parseMessage(JSON.stringify(message));
    if (parsed) this.events?.onMessage(parsed as StreamMessage);
  }

  private stats() {
    const s = this.s;
    return {
      gpu: { name: 'Demo GPU', usage: Math.round(s.gpu), temp: Math.round(s.temp), vramUsed: round1(s.vram), vramTotal: 16 },
      cpu: { usage: Math.round(s.cpu) },
      ram: { used: round1(s.ram), total: 32 },
      wifi: { connected: true, signal: Math.round(s.signal), band: '5 GHz', rate: 585 },
      net: { down: round1(s.down), up: round1(s.up) },
    };
  }

  private state() {
    const track = TRACKS[this.track]!;
    return {
      volume: this.audio.volume,
      muted: this.audio.muted,
      mic: { available: true, muted: this.audio.micMuted },
      media: { ...track, playing: this.playing, position: this.position, app: 'Demo player' },
    };
  }

  private sendState(): void {
    this.send({ type: 'state', ...this.state() });
  }

  private sendPower(): void {
    this.send({ type: 'power', pending: this.pending, secondsLeft: this.pending ? this.secondsLeft : 0 });
  }

  private skip(by: number): void {
    this.track = (this.track + by + TRACKS.length) % TRACKS.length;
    this.position = 0;
    this.playing = true;
  }

  private tick(): void {
    const s = this.s;
    s.gpu = drift(s.gpu, 38, 16, 3, 99);
    s.temp = drift(s.temp, 48 + s.gpu * 0.28, 1.2, 38, 90);
    s.vram = drift(s.vram, 6.2, 0.2, 2, 15.8);
    s.cpu = drift(s.cpu, 17, 10, 2, 98);
    s.ram = drift(s.ram, 14.1, 0.2, 8, 31);
    s.signal = drift(s.signal, 72, 4, 40, 100);
    s.down = drift(s.down, 36, 16, 0.4, 58);
    s.up = drift(s.up, 3.4, 2, 0.1, 9);
    if (this.playing) {
      this.position++;
      if (this.position >= TRACKS[this.track]!.duration) {
        this.skip(1);
        this.sendState();
      }
    }
    if (this.pending) {
      if (--this.secondsLeft <= 0) this.pending = null; // The demo PC never really goes down.
      this.sendPower();
    }
    this.send({ type: 'stats', t: Date.now(), ...this.stats() });
  }
}

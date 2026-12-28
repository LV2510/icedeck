// Message and data shapes from docs/PROTOCOL.md (v1).

export const ICONS = [
  'waveform', 'music', 'tab', 'doc', 'calendar', 'capture', 'globe', 'folder', 'terminal', 'chat',
  'mail', 'video', 'code', 'game', 'star', 'bolt', 'camera', 'note', 'cloud', 'app',
] as const;
export type IconName = (typeof ICONS)[number];

export const PRESETS = [
  { id: 'screenshot', name: 'Screenshot' },
  { id: 'snip', name: 'Snip an area' },
  { id: 'showDesktop', name: 'Show desktop' },
  { id: 'taskView', name: 'Task view' },
  { id: 'fileExplorer', name: 'File Explorer' },
  { id: 'settings', name: 'Windows Settings' },
] as const;
export type Preset = (typeof PRESETS)[number]['id'];

export type Target =
  | { type: 'app'; appId: string }
  | { type: 'url'; url: string }
  | { type: 'chromeTab' }
  | { type: 'keys'; preset: Preset }
  // File-only: carried through unchanged, whatever its fields are.
  | { type: 'command'; [field: string]: unknown };

export interface Launcher {
  id: string;
  label: string;
  icon: IconName;
  target: Target;
  available: boolean;
}

export interface AppEntry {
  name: string;
  appId: string;
}

export interface Gpu {
  name: string;
  usage: number | null;
  temp: number | null;
  vramUsed: number | null;
  vramTotal: number | null;
}
export interface Wifi {
  connected: boolean;
  signal: number | null;
  band: string | null;
  rate: number | null;
}
export interface Stats {
  gpu: Gpu | null;
  cpu: number | null;
  ram: { used: number; total: number } | null;
  wifi: Wifi | null;
  net: { down: number; up: number } | null;
}

export interface Media {
  title: string;
  artist: string;
  playing: boolean;
  position: number | null;
  duration: number | null;
}
export interface AudioState {
  volume: number | null;
  muted: boolean;
  mic: { available: boolean; muted: boolean };
  media: Media | null;
}

export interface Power {
  pending: 'restart' | 'shutdown' | null;
  secondsLeft: number;
}

export type Sample = number | null;
export interface History {
  gpu: Sample[];
  cpu: Sample[];
  netDown: Sample[];
  netUp: Sample[];
}

export interface Hello {
  type: 'hello';
  version: string;
  host: string;
  launchers: Launcher[];
  history: History;
  stats: Stats;
  state: AudioState;
  power: Power;
}

export type ActionResult = { ok: true } | { ok: false; error: string; message: string };

/** Messages that change what is on screen. */
export type StreamMessage =
  | Hello
  | { type: 'stats'; stats: Stats }
  | { type: 'state'; state: AudioState }
  | { type: 'config'; launchers: Launcher[] }
  | { type: 'power'; power: Power };

export type ServerMessage =
  | StreamMessage
  | { type: 'result'; id: string; result: ActionResult }
  | { type: 'pong' };

export type ActionName =
  | 'volume.set' | 'volume.step' | 'volume.mute' | 'mic.mute'
  | 'media.playPause' | 'media.next' | 'media.previous'
  | 'launch'
  | 'power.lock' | 'power.sleep' | 'power.restart' | 'power.shutdown' | 'power.cancel';

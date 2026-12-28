import type { Link } from '../client/client';
import { HISTORY_LENGTH } from '../protocol/parse';
import type { AudioState, History, Launcher, Media, Power, Sample, Stats, StreamMessage } from '../protocol/types';

// Pure state of the dashboard. `now` is always passed in, so it is testable.

/** A value the user just chose, shown until the agent confirms or overrules it. */
export interface Guess<T> {
  value: T;
  inFlight: number;
  /** After the last result, older `state` messages may still arrive until this time. */
  holdUntil: number;
}
export interface Guesses {
  volume?: Guess<number>;
  muted?: Guess<boolean>;
  micMuted?: Guess<boolean>;
  playing?: Guess<boolean>;
}
export type GuessKey = keyof Guesses;

/** The agent confirms changes within about 300 ms; allow some slack. */
export const HOLD_MS = 700;

export interface DeckState {
  link: Link;
  host: string;
  version: string;
  launchers: Launcher[];
  stats: Stats | null;
  history: History;
  audio: AudioState | null;
  /** Local time at which `audio.media.position` was right. */
  mediaAt: number;
  guesses: Guesses;
  power: Power;
}

export const NO_POWER: Power = { pending: null, secondsLeft: 0 };

export const initialDeck: DeckState = {
  link: 'connecting',
  host: '',
  version: '',
  launchers: [],
  stats: null,
  history: { gpu: [], cpu: [], netDown: [], netUp: [] },
  audio: null,
  mediaAt: 0,
  guesses: {},
  power: NO_POWER,
};

export const pushSample = (ring: readonly Sample[], value: Sample): Sample[] =>
  [...ring, value].slice(-HISTORY_LENGTH);

const appendStats = (h: History, s: Stats): History => ({
  gpu: pushSample(h.gpu, s.gpu?.usage ?? null),
  cpu: pushSample(h.cpu, s.cpu),
  netDown: pushSample(h.netDown, s.net?.down ?? null),
  netUp: pushSample(h.netUp, s.net?.up ?? null),
});

function serverValue(audio: AudioState, key: GuessKey): number | boolean | null | undefined {
  switch (key) {
    case 'volume':
      return audio.volume;
    case 'muted':
      return audio.muted;
    case 'micMuted':
      return audio.mic.muted;
    case 'playing':
      return audio.media?.playing;
  }
}

/** Drops guesses that are confirmed or whose hold time is over. */
export function reconcile(state: DeckState, now: number): DeckState {
  const keys = Object.keys(state.guesses) as GuessKey[];
  const done = keys.filter((key) => {
    const guess = state.guesses[key]!;
    if (guess.inFlight > 0) return false;
    return now >= guess.holdUntil || (state.audio !== null && serverValue(state.audio, key) === guess.value);
  });
  if (done.length === 0) return state;
  const guesses = { ...state.guesses };
  for (const key of done) delete guesses[key];
  return { ...state, guesses };
}

export function guess<K extends GuessKey>(
  state: DeckState, key: K, value: NonNullable<Guesses[K]>['value'], now: number,
): DeckState {
  const inFlight = (state.guesses[key]?.inFlight ?? 0) + 1;
  let next: DeckState = { ...state, guesses: { ...state.guesses, [key]: { value, inFlight, holdUntil: Infinity } } };
  if (key === 'playing' && state.audio?.media) {
    // Pin the position before the clock starts or stops.
    const media = { ...state.audio.media, position: mediaPosition(state, now) };
    next = { ...next, audio: { ...state.audio, media }, mediaAt: now };
  }
  return next;
}

/** An action came back. On failure the guess is dropped once nothing else is in flight. */
export function settle(state: DeckState, key: GuessKey, ok: boolean, now: number): DeckState {
  const current = state.guesses[key];
  if (!current) return state;
  const inFlight = Math.max(0, current.inFlight - 1);
  const holdUntil = inFlight > 0 ? Infinity : ok ? now + HOLD_MS : now;
  return reconcile({ ...state, guesses: { ...state.guesses, [key]: { ...current, inFlight, holdUntil } } }, now);
}

export function reduceMessage(state: DeckState, message: StreamMessage, now: number): DeckState {
  switch (message.type) {
    case 'hello': {
      const { history, stats } = message;
      const empty = Object.values(history).every((ring) => ring.length === 0);
      return {
        ...state,
        host: message.host,
        version: message.version,
        launchers: message.launchers,
        stats,
        // The history already ends with the current sample.
        history: empty ? appendStats(history, stats) : history,
        audio: message.state,
        mediaAt: now,
        guesses: {},
        power: message.power,
      };
    }
    case 'stats':
      return { ...state, stats: message.stats, history: appendStats(state.history, message.stats) };
    case 'state':
      return reconcile({ ...state, audio: message.state, mediaAt: now }, now);
    case 'config':
      return { ...state, launchers: message.launchers };
    case 'power':
      return { ...state, power: message.power };
  }
}

export function reduceLink(state: DeckState, link: Link): DeckState {
  if (link === 'online') return { ...state, link };
  // Freeze playback where it is; a countdown can no longer be followed.
  return { ...state, link, guesses: {}, power: NO_POWER };
}

// --- What the UI shows

export const isOnline = (s: DeckState): boolean => s.link === 'online';
export const shownVolume = (s: DeckState): number | null => s.guesses.volume?.value ?? s.audio?.volume ?? null;
export const shownMuted = (s: DeckState): boolean => s.guesses.muted?.value ?? s.audio?.muted ?? false;
export const shownMicMuted = (s: DeckState): boolean => s.guesses.micMuted?.value ?? s.audio?.mic.muted ?? false;
export const shownMedia = (s: DeckState): Media | null => s.audio?.media ?? null;
export const shownPlaying = (s: DeckState): boolean =>
  s.guesses.playing?.value ?? s.audio?.media?.playing ?? false;

export function mediaPosition(s: DeckState, now: number): number | null {
  const media = s.audio?.media;
  if (!media || media.position === null) return null;
  const position = media.position + (shownPlaying(s) ? Math.max(0, now - s.mediaAt) / 1000 : 0);
  return media.duration === null ? position : Math.min(media.duration, position);
}

import { describe, expect, it } from 'vitest';
import { parseMessage, parseStats } from '../protocol/parse';
import type { AudioState, StreamMessage } from '../protocol/types';
import {
  guess, HOLD_MS, initialDeck, mediaPosition, pushSample, reconcile, reduceLink, reduceMessage, settle, shownPlaying, shownVolume,
} from '../state/deck';
import { cleanSettings } from '../state/settings';
import { niceMax, shape } from '../ui/graph';

const audio = (volume: number, extra: Partial<AudioState> = {}): AudioState => ({
  volume, muted: false, mic: { available: true, muted: false },
  media: { title: 'T', artist: 'A', playing: true, position: 10, duration: 100 }, ...extra,
});
const at = (volume: number, now = 0) => reduceMessage(initialDeck, { type: 'state', state: audio(volume) }, now);

describe('history', () => {
  it('keeps the last 60 samples', () => {
    let ring: (number | null)[] = [];
    for (let i = 0; i < 75; i++) ring = pushSample(ring, i);
    expect(ring).toHaveLength(60);
    expect([ring[0], ring[59]]).toEqual([15, 74]);
  });

  it('seeds from hello and appends stats, with gaps for missing sections', () => {
    const hello = parseMessage(JSON.stringify({
      type: 'hello', history: { gpu: [1, 2], cpu: [3, 4], netDown: [], netUp: [] }, stats: { cpu: { usage: 4 } },
    })) as StreamMessage;
    let s = reduceMessage(initialDeck, hello, 0);
    expect(s.history.cpu).toEqual([3, 4]);
    s = reduceMessage(s, { type: 'stats', stats: parseStats({ gpu: null, cpu: { usage: 9 } }) }, 0);
    expect(s.history.cpu).toEqual([3, 4, 9]);
    expect(s.history.gpu).toEqual([1, 2, null]);
  });
});

describe('optimistic values', () => {
  it('shows the guess, ignores stale states, accepts the confirmation', () => {
    let s = guess(at(46), 'volume', 51, 0);
    expect(shownVolume(s)).toBe(51);
    s = reduceMessage(s, { type: 'state', state: audio(46) }, 10);
    expect(shownVolume(s)).toBe(51);
    s = settle(s, 'volume', true, 50);
    s = reduceMessage(s, { type: 'state', state: audio(46) }, 60);
    expect(shownVolume(s)).toBe(51);
    s = reduceMessage(s, { type: 'state', state: audio(51) }, 100);
    expect(s.guesses.volume).toBeUndefined();
    expect(shownVolume(s)).toBe(51);
  });

  it('keeps the newest guess while several steps are in flight', () => {
    let s = guess(guess(at(46), 'volume', 51, 0), 'volume', 56, 10);
    s = settle(s, 'volume', true, 20);
    s = reduceMessage(s, { type: 'state', state: audio(51) }, 30);
    expect(shownVolume(s)).toBe(56);
    s = settle(s, 'volume', true, 40);
    expect(shownVolume(reduceMessage(s, { type: 'state', state: audio(56) }, 50))).toBe(56);
  });

  it('falls back to the agent on failure and after the hold time', () => {
    const failed = settle(guess(at(46), 'volume', 51, 0), 'volume', false, 10);
    expect(shownVolume(failed)).toBe(46);
    const unconfirmed = settle(guess(at(46), 'volume', 51, 0), 'volume', true, 10);
    expect(shownVolume(reconcile(unconfirmed, 10 + HOLD_MS - 1))).toBe(51);
    expect(shownVolume(reconcile(unconfirmed, 10 + HOLD_MS))).toBe(46);
  });
});

describe('media and link', () => {
  it('advances locally, stops on pause and at the end', () => {
    let s = at(46, 1000);
    expect(mediaPosition(s, 6000)).toBe(15);
    expect(mediaPosition(s, 1_000_000)).toBe(100);
    s = guess(s, 'playing', false, 6000);
    expect(shownPlaying(s)).toBe(false);
    expect(mediaPosition(s, 60_000)).toBe(15);
    const none = reduceMessage(s, { type: 'state', state: audio(1, { media: null }) }, 0);
    expect(mediaPosition(none, 5)).toBeNull();
  });

  it('keeps values but drops guesses and countdown when the link is lost', () => {
    let s = reduceMessage(guess(at(46), 'volume', 51, 0), { type: 'power', power: { pending: 'restart', secondsLeft: 5 } }, 0);
    s = reduceLink(s, 'reconnecting');
    expect(shownVolume(s)).toBe(46);
    expect(s.power.pending).toBeNull();
  });
});

describe('settings', () => {
  it('repairs bad values and keeps warm below hot', () => {
    expect(cleanSettings(null)).toEqual({ deviceName: 'iPad', warm: 65, hot: 80, volumeStep: 5 });
    const s = cleanSettings({ warm: 90, hot: 50, volumeStep: 3 });
    expect(s.hot).toBeGreaterThan(s.warm);
    expect(s.volumeStep).toBe(5);
  });
});

describe('graphs', () => {
  it('right-aligns a partial ring and leaves gaps', () => {
    const s = shape([10, null, 20, 30], 590, 100, (v) => v);
    expect(s.line).toBe('M560.0 10.0h0M580.0 20.0L590.0 30.0');
    expect(s.area).toBe('M560.0 10.0V100H560.0ZM580.0 20.0L590.0 30.0V100H580.0Z');
    expect(s.end).toEqual({ x: 590, y: 30 });
    expect(shape([], 590, 100, (v) => v)).toEqual({ line: '', area: '', end: null });
  });

  it('picks round axis limits', () => {
    expect([0, 3.1, 52, 60, 61, 940].map((v) => niceMax([v, null], 2))).toEqual([2, 4, 60, 60, 80, 1000]);
  });
});

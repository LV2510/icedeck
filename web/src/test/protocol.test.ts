import { describe, expect, it } from 'vitest';
import { backoff } from '../client/client';
import { launcherError, listError, move, newLauncher, toRequest, urlError } from '../protocol/launchers';
import { pairError } from '../protocol/pairing';
import { parseApps, parseLaunchers, parseMessage, parseStats } from '../protocol/parse';
import type { Launcher } from '../protocol/types';

const spotify: Launcher = { id: 'spotify', label: 'Spotify', icon: 'music', target: { type: 'app', appId: 'x!y' }, available: true };

describe('parseMessage', () => {
  it('reads the stats example of the contract', () => {
    const m = parseMessage(JSON.stringify({
      type: 'stats', t: 1798450000000,
      gpu: { name: 'RTX', usage: 34, temp: 58, vramUsed: 6.2, vramTotal: 16.0 },
      cpu: { usage: 18 }, ram: { used: 14.1, total: 32.0 },
      wifi: { connected: true, signal: 72, band: '5 GHz', rate: 585 }, net: { down: 42.6, up: 3.1 },
    }));
    expect(m).toEqual({
      type: 'stats',
      stats: {
        gpu: { name: 'RTX', usage: 34, temp: 58, vramUsed: 6.2, vramTotal: 16 },
        cpu: 18, ram: { used: 14.1, total: 32 },
        wifi: { connected: true, signal: 72, band: '5 GHz', rate: 585 }, net: { down: 42.6, up: 3.1 },
      },
    });
  });

  it('turns missing sections into null, never zero or NaN', () => {
    expect(parseStats({ gpu: null, cpu: { usage: 'x' }, wifi: { connected: false } })).toEqual({
      gpu: null, cpu: null, ram: null, net: null,
      wifi: { connected: false, signal: null, band: null, rate: null },
    });
    expect(parseStats(undefined).wifi).toBeNull();
  });

  it('reads state, power, results and config', () => {
    expect(parseMessage('{"type":"state","volume":46,"muted":false,"mic":{"available":true,"muted":true},"media":null}')).toEqual({
      type: 'state', state: { volume: 46, muted: false, mic: { available: true, muted: true }, media: null },
    });
    expect(parseMessage('{"type":"power","pending":"restart","secondsLeft":7}')).toEqual({ type: 'power', power: { pending: 'restart', secondsLeft: 7 } });
    expect(parseMessage('{"type":"result","id":"a1","ok":true}')).toEqual({ type: 'result', id: 'a1', result: { ok: true } });
    expect(parseMessage('{"type":"result","id":"a1","ok":false,"error":"unavailable","message":"No"}')).toMatchObject({ result: { ok: false, error: 'unavailable', message: 'No' } });
    expect(parseMessage('{"type":"config","launchers":[]}')).toEqual({ type: 'config', launchers: [] });
  });

  it('accepts a hello with empty sections and trims history to 60', () => {
    const m = parseMessage(JSON.stringify({ type: 'hello', host: 'PC', stats: {}, state: {}, history: { gpu: Array(70).fill(1), cpu: [null, 2] } }));
    if (m?.type !== 'hello') throw new Error('not a hello');
    expect(m.history.gpu).toHaveLength(60);
    expect(m.history.cpu).toEqual([null, 2]);
    expect(m.power.pending).toBeNull();
    expect(m.state.volume).toBeNull();
  });

  it('ignores garbage', () => {
    for (const bad of ['', '{', '[]', 'null', '{"type":"new"}', 12, undefined]) expect(parseMessage(bad)).toBeNull();
  });

  it('keeps command targets intact and drops unusable launchers', () => {
    const command = { type: 'command', path: 'C:\\a.exe', args: ['-x'] };
    const [first, ...rest] = parseLaunchers([
      { id: 'c', label: 'Tool', icon: 'nope', target: command },
      { id: '', label: 'x', target: { type: 'chromeTab' } },
      { id: 'k', label: 'x', target: { type: 'keys', preset: 'formatDisk' } },
    ]);
    expect(first).toMatchObject({ icon: 'app', target: command, available: true });
    expect(rest).toEqual([]);
    expect(parseApps({ apps: [{ name: 'A', appId: 'a' }, { name: 'B' }] })).toEqual([{ name: 'A', appId: 'a' }]);
  });
});

describe('launchers', () => {
  it('validates web addresses', () => {
    expect(urlError('https://example.com/a?b=1')).toBeNull();
    expect(urlError(' http://192.168.1.5:3000 ')).toBeNull();
    for (const bad of ['', 'example.com', 'javascript:alert(1)', 'file:///c:/x', 'https://', `https://a.b/${'x'.repeat(2048)}`]) {
      expect(urlError(bad), bad.slice(0, 30)).not.toBeNull();
    }
  });

  it('validates fields and the whole list', () => {
    expect(launcherError(spotify)).toBeNull();
    expect(launcherError({ ...spotify, label: '  ' })).toMatch(/name/);
    expect(launcherError({ ...spotify, label: 'x'.repeat(21) })).toMatch(/20/);
    expect(launcherError({ ...spotify, id: 'Bad Id' })).toMatch(/id/);
    expect(listError([spotify, { ...spotify }])).toMatchObject({ index: 1 });
    expect(listError(Array.from({ length: 7 }, (_, i) => ({ ...spotify, id: `a${i}` })))).toMatchObject({ index: 6 });
  });

  it('lets an untouched launcher without an app id through', () => {
    const missing: Launcher = { ...spotify, target: { type: 'app', appId: '' }, available: false };
    expect(listError([missing])).toMatchObject({ index: 0 });
    expect(listError([missing], [missing])).toBeNull();
  });

  it('builds the request, moves and creates', () => {
    const command: Launcher = { ...spotify, id: 'c', label: ' Tool ', target: { type: 'command', path: 'x', args: [] } };
    const sent = toRequest([{ ...spotify, label: ' Music ', target: { type: 'url', url: ' https://a.b ' } }, command]);
    expect(sent[0]).toEqual({ id: 'spotify', label: 'Music', icon: 'music', target: { type: 'url', url: 'https://a.b' } });
    expect(sent[1]).toEqual({ id: 'c', label: ' Tool ', icon: 'music', target: command.target });
    expect(move(['a', 'b', 'c'], 2, 0)).toEqual(['c', 'a', 'b']);
    expect(move(['a'], 0, -1)).toEqual(['a']);
    expect(newLauncher([]).id).toMatch(/^[a-z0-9-]{1,40}$/);
  });
});

describe('pairing errors', () => {
  it('maps status and code', () => {
    expect(pairError(403, 'bad_code').kind).toBe('badCode');
    expect(pairError(429, 'locked', 41.2)).toMatchObject({ kind: 'locked', retryAfter: 42 });
    expect(pairError(429, 'locked')).toMatchObject({ retryAfter: 60 });
    expect(pairError(0, '')).toMatchObject({ kind: 'other', message: expect.stringContaining('reach') });
    expect(pairError(400, 'bad_request').kind).toBe('other');
    expect(pairError(403, 'forbidden').kind).toBe('other');
  });
});

it('backs off from 0.5 s to 5 s', () => {
  expect([0, 1, 2, 3, 4, 5, 99].map(backoff)).toEqual([500, 1000, 2000, 4000, 5000, 5000, 5000]);
});

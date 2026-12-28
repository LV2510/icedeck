import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ACTION_TIMEOUT, AgentClient, SILENCE_LIMIT } from '../client/agent';

class FakeSocket {
  static all: FakeSocket[] = [];
  static get last() {
    return FakeSocket.all.at(-1)!;
  }
  sent: Record<string, unknown>[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: { data: string }) => void) | null = null;
  onclose: ((e: { code: number }) => void) | null = null;
  constructor(readonly url: string) {
    FakeSocket.all.push(this);
  }
  send(text: string) {
    this.sent.push(JSON.parse(text));
  }
  close() {}
  hello() {
    this.onopen?.();
    this.onmessage?.({ data: '{"type":"hello","host":"PC"}' });
  }
}

let token: string | null;
let visible: EventTarget & { visibilityState: string };
const events = { onMessage: vi.fn(), onLink: vi.fn(), onUnauthorized: vi.fn() };
const make = () => {
  const client = new AgentClient({ get: () => token, set: (t) => void (token = t) });
  client.connect(events);
  return client;
};

beforeEach(() => {
  vi.useFakeTimers();
  token = 'secret';
  FakeSocket.all = [];
  visible = Object.assign(new EventTarget(), { visibilityState: 'visible' });
  vi.stubGlobal('document', visible);
  vi.stubGlobal('window', new EventTarget());
  vi.stubGlobal('location', { protocol: 'http:', host: '192.168.1.20:8765' });
  vi.stubGlobal('WebSocket', FakeSocket);
  Object.values(events).forEach((f) => f.mockClear());
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('AgentClient', () => {
  it('authenticates in the first message, never in the URL, and pings', () => {
    make();
    const s = FakeSocket.last;
    expect(s.url).toBe('ws://192.168.1.20:8765/ws');
    s.hello();
    expect(s.sent).toEqual([{ type: 'auth', token: 'secret' }]);
    expect(events.onLink).toHaveBeenLastCalledWith('online');
    for (let i = 0; i < 10; i++) {
      vi.advanceTimersByTime(1000);
      s.onmessage?.({ data: '{"type":"stats"}' });
    }
    expect(s.sent.at(-1)).toEqual({ type: 'ping' });
  });

  it('matches results by id and times out', async () => {
    const client = make();
    const s = FakeSocket.last;
    s.hello();
    const first = client.action('launch', { id: 'x' });
    const second = client.action('media.next');
    expect(s.sent[1]).toEqual({ type: 'action', id: 'a1', name: 'launch', args: { id: 'x' } });
    expect(s.sent[2]).toEqual({ type: 'action', id: 'a2', name: 'media.next' });
    s.onmessage?.({ data: '{"type":"result","id":"a1","ok":false,"error":"unavailable","message":"Not installed"}' });
    expect(await first).toEqual({ ok: false, error: 'unavailable', message: 'Not installed' });
    for (let t = 0; t < ACTION_TIMEOUT; t += 1000) {
      s.onmessage?.({ data: '{"type":"pong"}' });
      vi.advanceTimersByTime(1000);
    }
    expect(await second).toMatchObject({ ok: false, error: 'timeout' });
  });

  it('reconnects on the backoff schedule and restarts it after a hello', async () => {
    const client = make();
    for (const delay of [500, 1000, 2000, 4000, 5000, 5000]) {
      const count = FakeSocket.all.length;
      FakeSocket.last.onclose?.({ code: 1006 });
      expect(events.onLink).toHaveBeenLastCalledWith('reconnecting');
      vi.advanceTimersByTime(delay - 1);
      expect(FakeSocket.all).toHaveLength(count);
      vi.advanceTimersByTime(1);
      expect(FakeSocket.all).toHaveLength(count + 1);
    }
    FakeSocket.last.hello();
    const waiting = client.action('power.lock');
    const count = FakeSocket.all.length;
    FakeSocket.last.onclose?.({ code: 1006 });
    expect(await waiting).toMatchObject({ error: 'offline' });
    vi.advanceTimersByTime(500);
    expect(FakeSocket.all).toHaveLength(count + 1);
  });

  it('gives up a silent connection', () => {
    make();
    FakeSocket.last.hello();
    vi.advanceTimersByTime(SILENCE_LIMIT + 1000);
    expect(events.onLink).toHaveBeenLastCalledWith('reconnecting');
  });

  it('reconnects at once when the page is shown or the network returns', () => {
    make();
    FakeSocket.last.onclose?.({ code: 1006 });
    visible.dispatchEvent(new Event('visibilitychange'));
    expect(FakeSocket.all).toHaveLength(2);
    window.dispatchEvent(new Event('online'));
    expect(FakeSocket.all).toHaveLength(3);
    FakeSocket.last.hello();
    visible.dispatchEvent(new Event('visibilitychange'));
    expect(FakeSocket.all).toHaveLength(3);
  });

  it('drops the token on 4401 and stays away; 4403 keeps it', () => {
    make();
    FakeSocket.last.onclose?.({ code: 4403 });
    expect(events.onLink).toHaveBeenLastCalledWith('refused');
    expect(token).toBe('secret');
    vi.advanceTimersByTime(500);
    FakeSocket.last.onclose?.({ code: 4401 });
    expect(token).toBeNull();
    expect(events.onUnauthorized).toHaveBeenCalledOnce();
    vi.advanceTimersByTime(60_000);
    expect(FakeSocket.all).toHaveLength(2);
  });

  it('sends the token as a Bearer header and treats 401 as unpaired', async () => {
    const client = make();
    const fetchMock = vi.fn(async (_path: string, _init: RequestInit) => new Response('{"error":"unauthorized"}', { status: 401 }));
    vi.stubGlobal('fetch', fetchMock);
    await expect(client.getApps()).rejects.toThrow();
    expect(fetchMock.mock.calls[0]![0]).toBe('/api/apps');
    expect(fetchMock.mock.calls[0]![1].headers).toMatchObject({ Authorization: 'Bearer secret' });
    expect(events.onUnauthorized).toHaveBeenCalledOnce();
  });

  it('maps pairing answers', async () => {
    token = null;
    const client = make();
    vi.stubGlobal('fetch', async () => new Response('{"error":"locked","retryAfter":30}', { status: 429 }));
    expect(await client.pair('123456', 'iPad')).toMatchObject({ ok: false, error: { kind: 'locked', retryAfter: 30 } });
    vi.stubGlobal('fetch', async () => Promise.reject(new TypeError('network')));
    expect(await client.pair('123456', 'iPad')).toMatchObject({ ok: false, error: { kind: 'other' } });
    vi.stubGlobal('fetch', async () => new Response('{"token":"new","deviceId":"d"}'));
    expect(await client.pair('123456', 'iPad')).toEqual({ ok: true });
    expect(token).toBe('new');
  });
});

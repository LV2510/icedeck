import { toRequest } from '../protocol/launchers';
import { pairError, type PairResult } from '../protocol/pairing';
import { parseApps, parseLaunchers, parseMessage } from '../protocol/parse';
import type { ActionName, ActionResult, AppEntry, Launcher } from '../protocol/types';
import { backoff, type Client, type ClientEvents, type Link } from './client';

export const PING_EVERY = 10_000;
export const ACTION_TIMEOUT = 5_000;
/** Stats arrive every second, so this much silence means the link is dead. */
export const SILENCE_LIMIT = 6_000;
const HELLO_TIMEOUT = 8_000;
const REST_TIMEOUT = 8_000;
const APPS_TIMEOUT = 25_000;

const OFFLINE: ActionResult = { ok: false, error: 'offline', message: 'Not connected to the PC.' };
const TIMED_OUT: ActionResult = { ok: false, error: 'timeout', message: 'The PC did not answer.' };

export interface TokenStore {
  get(): string | null;
  set(token: string | null): void;
}

class HttpError extends Error {
  constructor(readonly status: number, readonly code: string, message: string, readonly retryAfter?: unknown) {
    super(message);
  }
}

interface Waiting {
  resolve(result: ActionResult): void;
  timer: ReturnType<typeof setTimeout>;
}

export class AgentClient implements Client {
  private events: ClientEvents | null = null;
  private socket: WebSocket | null = null;
  private online = false;
  private attempt = 0;
  private nextId = 1;
  private lastHeard = 0;
  private retryTimer: ReturnType<typeof setTimeout> | undefined;
  private helloTimer: ReturnType<typeof setTimeout> | undefined;
  private pingTimer: ReturnType<typeof setInterval> | undefined;
  private watchTimer: ReturnType<typeof setInterval> | undefined;
  private readonly waiting = new Map<string, Waiting>();

  constructor(private readonly tokens: TokenStore) {}

  isPaired(): boolean {
    return this.tokens.get() !== null;
  }

  connect(events: ClientEvents): void {
    this.disconnect();
    this.events = events;
    this.attempt = 0;
    document.addEventListener('visibilitychange', this.wake);
    window.addEventListener('online', this.wake);
    events.onLink('connecting');
    this.open();
  }

  disconnect(): void {
    document.removeEventListener('visibilitychange', this.wake);
    window.removeEventListener('online', this.wake);
    this.events = null;
    this.drop();
  }

  action(name: ActionName, args?: Record<string, unknown>): Promise<ActionResult> {
    const socket = this.socket;
    if (!socket || !this.online) return Promise.resolve(OFFLINE);
    const id = `a${this.nextId++}`;
    return new Promise((resolve) => {
      const timer = setTimeout(() => this.settle(id, TIMED_OUT), ACTION_TIMEOUT);
      this.waiting.set(id, { resolve, timer });
      socket.send(JSON.stringify({ type: 'action', id, name, ...(args && { args }) }));
    });
  }

  async pair(code: string, deviceName: string): Promise<PairResult> {
    try {
      const body = await this.request('POST', '/api/pair', { code, deviceName });
      const token = (body as { token?: unknown } | null)?.token;
      if (typeof token !== 'string' || !token) return { ok: false, error: pairError(500, '') };
      this.tokens.set(token);
      return { ok: true };
    } catch (e) {
      const known = e instanceof HttpError;
      return { ok: false, error: known ? pairError(e.status, e.code, e.retryAfter) : pairError(0, '') };
    }
  }

  async forget(): Promise<boolean> {
    // Close first: the agent answers this call by closing the socket with 4401.
    this.disconnect();
    let told = true;
    try {
      await this.request('DELETE', '/api/devices/self');
    } catch (e) {
      // 401 means the PC has already forgotten this device.
      told = e instanceof HttpError && e.status === 401;
    }
    this.tokens.set(null);
    return told;
  }

  async getApps(): Promise<AppEntry[]> {
    return parseApps(await this.authed('GET', '/api/apps', undefined, APPS_TIMEOUT));
  }

  async putLaunchers(launchers: readonly Launcher[]): Promise<Launcher[]> {
    const body = await this.authed('PUT', '/api/launchers', { launchers: toRequest(launchers) });
    return parseLaunchers((body as { launchers?: unknown } | null)?.launchers);
  }

  // --- REST

  private async authed(method: string, path: string, body?: unknown, timeout?: number): Promise<unknown> {
    try {
      return await this.request(method, path, body, timeout);
    } catch (e) {
      if (!(e instanceof HttpError)) throw new Error('Can’t reach the PC.');
      if (e.status === 401) this.unauthorized();
      throw e;
    }
  }

  private async request(method: string, path: string, body?: unknown, timeout = REST_TIMEOUT): Promise<unknown> {
    const headers: Record<string, string> = {};
    const token = this.tokens.get();
    if (token) headers.Authorization = `Bearer ${token}`;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const res = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store',
      signal: AbortSignal.timeout(timeout),
    });
    const data = (await res.json().catch(() => null)) as Record<string, unknown> | null;
    if (res.ok) return data;
    const message = typeof data?.message === 'string' && data.message ? data.message : `The PC answered with error ${res.status}.`;
    throw new HttpError(res.status, String(data?.error ?? ''), message, data?.retryAfter);
  }

  // --- WebSocket

  private open(): void {
    this.drop();
    const token = this.tokens.get();
    if (!this.events || !token) return;
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    const socket = new WebSocket(`${scheme}://${location.host}/ws`);
    this.socket = socket;
    this.helloTimer = setTimeout(() => this.lost(), HELLO_TIMEOUT);
    socket.onopen = () => socket.send(JSON.stringify({ type: 'auth', token }));
    socket.onmessage = (e) => this.receive(e.data);
    socket.onclose = (e) => {
      if (e.code === 4401) this.unauthorized();
      else this.lost(e.code === 4403 ? 'refused' : 'reconnecting');
    };
  }

  private receive(frame: unknown): void {
    this.lastHeard = Date.now();
    const message = parseMessage(frame);
    if (!message || message.type === 'pong') return;
    if (message.type === 'result') {
      this.settle(message.id, message.result);
      return;
    }
    if (message.type === 'hello') {
      clearTimeout(this.helloTimer);
      this.online = true;
      this.attempt = 0;
      clearInterval(this.pingTimer);
      clearInterval(this.watchTimer);
      this.pingTimer = setInterval(() => this.socket?.send('{"type":"ping"}'), PING_EVERY);
      this.watchTimer = setInterval(() => {
        if (Date.now() - this.lastHeard > SILENCE_LIMIT) this.lost();
      }, 1000);
      this.events?.onMessage(message);
      this.events?.onLink('online');
      return;
    }
    if (this.online) this.events?.onMessage(message);
  }

  /** The connection is gone: report it and schedule the next attempt. */
  private lost(link: Link = 'reconnecting'): void {
    this.drop();
    if (!this.events) return;
    this.events.onLink(link);
    this.retryTimer = setTimeout(() => this.open(), backoff(this.attempt++));
  }

  /** Lets go of the socket at once; a dead one can take minutes to report its close. */
  private drop(): void {
    clearTimeout(this.retryTimer);
    clearTimeout(this.helloTimer);
    clearInterval(this.pingTimer);
    clearInterval(this.watchTimer);
    this.online = false;
    const socket = this.socket;
    this.socket = null;
    if (socket) {
      socket.onopen = socket.onmessage = socket.onclose = null;
      socket.close();
    }
    for (const id of [...this.waiting.keys()]) this.settle(id, OFFLINE);
  }

  private settle(id: string, result: ActionResult): void {
    const entry = this.waiting.get(id);
    if (!entry) return;
    this.waiting.delete(id);
    clearTimeout(entry.timer);
    entry.resolve(result);
  }

  private unauthorized(): void {
    const events = this.events;
    this.tokens.set(null);
    this.disconnect();
    events?.onUnauthorized();
  }

  /** Back on screen or back on the network: reconnect now instead of waiting. */
  private readonly wake = (): void => {
    if (document.visibilityState !== 'visible' || !this.events) return;
    if (this.online && Date.now() - this.lastHeard < 2500) return;
    this.attempt = 0;
    if (this.online) this.events.onLink('reconnecting');
    this.open();
  };
}

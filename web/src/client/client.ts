import type { PairResult } from '../protocol/pairing';
import type { ActionName, ActionResult, AppEntry, Launcher, StreamMessage } from '../protocol/types';

export type Link = 'connecting' | 'online' | 'reconnecting' | 'refused';

export interface ClientEvents {
  onMessage(message: StreamMessage): void;
  onLink(link: Link): void;
  onUnauthorized(): void;
}

/** What the UI talks to. The real agent and the demo simulator both implement it. */
export interface Client {
  isPaired(): boolean;
  /** Connects and keeps the connection alive until disconnect(). */
  connect(events: ClientEvents): void;
  disconnect(): void;
  /** Never rejects: timeouts and lost connections come back as `ok: false`. */
  action(name: ActionName, args?: Record<string, unknown>): Promise<ActionResult>;
  pair(code: string, deviceName: string): Promise<PairResult>;
  /** Forgets the token. Resolves to false when the PC could not be told. */
  forget(): Promise<boolean>;
  /** These two reject with an Error whose message can be shown. */
  getApps(): Promise<AppEntry[]>;
  putLaunchers(launchers: readonly Launcher[]): Promise<Launcher[]>;
}

export const BACKOFF_FIRST = 500;
export const BACKOFF_MAX = 5000;

/** Delay before reconnect attempt `n` (0-based): 0.5, 1, 2, 4, 5, 5, ... seconds. */
export const backoff = (n: number): number => Math.min(BACKOFF_MAX, BACKOFF_FIRST * 2 ** Math.min(n, 10));

import type { Client } from '../client/client';
import type { PairResult } from '../protocol/pairing';
import type { ActionName, ActionResult, Launcher } from '../protocol/types';
import {
  guess, HOLD_MS, initialDeck, isOnline, reconcile, reduceLink, reduceMessage, settle, shownMicMuted, shownMuted,
  shownPlaying, shownVolume, type DeckState, type GuessKey,
} from './deck';
import { cleanSettings, loadSettings, storage, type Settings } from './settings';
import { createStore } from './store';

export interface Toast {
  id: number;
  text: string;
}
export interface UiState {
  paired: boolean;
  /** Shown on the pairing screen, for example after the PC removed this device. */
  notice: string;
  toast: Toast | null;
}

const TOAST_MS = 4000;

/** Connects the client to the stores and offers one method per user action. */
export class Controller {
  readonly deck = createStore<DeckState>(initialDeck);
  readonly ui;
  readonly settings;
  private toastTimer: ReturnType<typeof setTimeout> | undefined;
  private toastId = 0;

  constructor(readonly client: Client, private readonly settingsKey: string) {
    this.ui = createStore<UiState>({ paired: client.isPaired(), notice: '', toast: null });
    this.settings = createStore<Settings>(loadSettings(settingsKey));
  }

  start(): void {
    if (!this.ui.get().paired) return;
    this.client.connect({
      onMessage: (m) => this.deck.set((s) => reduceMessage(s, m, Date.now())),
      onLink: (link) => this.deck.set((s) => reduceLink(s, link)),
      onUnauthorized: () => this.unpaired('This iPad is no longer paired with the PC.'),
    });
  }

  toast(text: string): void {
    clearTimeout(this.toastTimer);
    this.ui.set((u) => ({ ...u, toast: { id: ++this.toastId, text } }));
    this.toastTimer = setTimeout(() => this.ui.set((u) => ({ ...u, toast: null })), TOAST_MS);
  }

  updateSettings(patch: Partial<Settings>): void {
    const next = cleanSettings({ ...this.settings.get(), ...patch });
    this.settings.set(next);
    storage.set(this.settingsKey, JSON.stringify(next));
  }

  // --- Pairing

  async pair(code: string): Promise<PairResult> {
    const result = await this.client.pair(code, this.settings.get().deviceName.trim() || 'iPad');
    if (result.ok) {
      this.deck.set(initialDeck);
      this.ui.set((u) => ({ ...u, paired: true, notice: '' }));
      this.start();
    }
    return result;
  }

  async forget(): Promise<void> {
    const told = await this.client.forget();
    this.unpaired(told ? '' : 'The PC could not be reached, so it still lists this iPad. Remove it there too.');
  }

  private unpaired(notice: string): void {
    this.deck.set(initialDeck);
    this.ui.set((u) => ({ ...u, paired: false, notice, toast: null }));
  }

  // --- Actions

  private async run(name: ActionName, args?: Record<string, unknown>): Promise<ActionResult> {
    const result = await this.client.action(name, args);
    // A lost connection already shows in the header.
    if (!result.ok && result.error !== 'offline') this.toast(result.message);
    return result;
  }

  private async optimistic(key: GuessKey, action: Promise<ActionResult>): Promise<void> {
    const result = await action;
    this.deck.set((s) => settle(s, key, result.ok, Date.now()));
    setTimeout(() => this.deck.set((s) => reconcile(s, Date.now())), HOLD_MS + 20);
  }

  stepVolume(direction: 1 | -1): void {
    const state = this.deck.get();
    const volume = shownVolume(state);
    if (volume === null || !isOnline(state)) return;
    const target = Math.min(100, Math.max(0, volume + direction * this.settings.get().volumeStep));
    if (target === volume) return;
    this.deck.set((s) => guess(s, 'volume', target, Date.now()));
    void this.optimistic('volume', this.run('volume.step', { delta: target - volume }));
  }

  toggleMute(): void {
    const on = !shownMuted(this.deck.get());
    this.deck.set((s) => guess(s, 'muted', on, Date.now()));
    void this.optimistic('muted', this.run('volume.mute', { on }));
  }

  toggleMic(): void {
    const on = !shownMicMuted(this.deck.get());
    this.deck.set((s) => guess(s, 'micMuted', on, Date.now()));
    void this.optimistic('micMuted', this.run('mic.mute', { on }));
  }

  playPause(): void {
    this.deck.set((s) => guess(s, 'playing', !shownPlaying(s), Date.now()));
    void this.optimistic('playing', this.run('media.playPause'));
  }

  skip(direction: 'next' | 'previous'): void {
    void this.run(`media.${direction}`);
  }

  async launch(launcher: Launcher): Promise<boolean> {
    return (await this.run('launch', { id: launcher.id })).ok;
  }

  async lock(): Promise<void> {
    await this.run('power.lock');
  }

  async power(kind: 'sleep' | 'restart' | 'shutdown'): Promise<void> {
    const result = await this.client.action(`power.${kind}`, { confirm: true });
    // A PC that falls asleep may never answer, and that is a success.
    const asleep = kind === 'sleep' && !result.ok && result.error === 'timeout';
    if (!result.ok && result.error !== 'offline' && !asleep) this.toast(result.message);
  }

  async cancelPower(): Promise<void> {
    await this.run('power.cancel');
  }
}

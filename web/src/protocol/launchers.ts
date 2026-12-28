import { ICONS, PRESETS, type Launcher, type Target } from './types';

export const MAX_LAUNCHERS = 6;
export const MAX_LABEL = 20;
export const MAX_URL = 2048;

export function urlError(url: string): string | null {
  const text = url.trim();
  if (!text) return 'Enter a web address.';
  if (text.length > MAX_URL) return 'The web address is too long.';
  if (!/^https?:\/\//i.test(text)) return 'The address must start with http:// or https://';
  try {
    return new URL(text).hostname ? null : 'That is not a valid web address.';
  } catch {
    return 'That is not a valid web address.';
  }
}

function targetError(target: Target): string | null {
  switch (target.type) {
    case 'app':
      return target.appId ? null : 'Choose an app.';
    case 'url':
      return urlError(target.url);
    case 'keys':
      return PRESETS.some((p) => p.id === target.preset) ? null : 'Choose a shortcut.';
    default:
      return null;
  }
}

export function launcherError(l: Launcher): string | null {
  if (!/^[a-z0-9-]{1,40}$/.test(l.id)) return 'This launcher has an invalid id.';
  const label = l.label.trim();
  if (!label) return 'Enter a name.';
  if ([...label].length > MAX_LABEL) return `Use at most ${MAX_LABEL} characters for the name.`;
  if (!ICONS.includes(l.icon)) return 'Choose an icon.';
  return targetError(l.target);
}

/**
 * First problem in the list, or null. Launchers that are still exactly what the
 * agent sent are its business (an app that was never found may have no id).
 */
export function listError(
  draft: readonly Launcher[],
  original: readonly Launcher[] = [],
): { index: number; message: string } | null {
  if (draft.length > MAX_LAUNCHERS) return { index: MAX_LAUNCHERS, message: `At most ${MAX_LAUNCHERS} launchers.` };
  const seen = new Set<string>();
  for (const [index, l] of draft.entries()) {
    if (seen.has(l.id)) return { index, message: 'Two launchers share the same id.' };
    seen.add(l.id);
    if (original.includes(l)) continue;
    const message = launcherError(l);
    if (message) return { index, message };
  }
  return null;
}

/** Request form: trimmed, without the agent-owned `available` flag. */
export function toRequest(launchers: readonly Launcher[]): Omit<Launcher, 'available'>[] {
  return launchers.map(({ id, label, icon, target }) => {
    if (target.type === 'command') return { id, label, icon, target };
    return {
      id,
      label: label.trim(),
      icon,
      target: target.type === 'url' ? { type: 'url', url: target.url.trim() } : target,
    };
  });
}

export function newLauncher(existing: readonly Launcher[]): Launcher {
  let id: string;
  do {
    // crypto.randomUUID is missing on plain-HTTP pages, so keep it simple.
    id = `l-${Math.random().toString(36).slice(2, 10)}`;
  } while (existing.some((l) => l.id === id));
  return { id, label: '', icon: 'app', target: { type: 'app', appId: '' }, available: true };
}

export function move<T>(items: readonly T[], from: number, to: number): T[] {
  const out = [...items];
  if (from < 0 || from >= out.length || to < 0 || to >= out.length) return out;
  out.splice(to, 0, ...out.splice(from, 1));
  return out;
}

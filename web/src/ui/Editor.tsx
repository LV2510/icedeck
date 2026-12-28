import { useEffect, useMemo, useState } from 'react';
import { launcherError, listError, MAX_LABEL, MAX_LAUNCHERS, MAX_URL, move, newLauncher } from '../protocol/launchers';
import { ICONS, PRESETS, type AppEntry, type Launcher, type Target } from '../protocol/types';
import { useController } from './context';
import { Icon } from './icons';

const KINDS: { type: Target['type']; name: string }[] = [
  { type: 'app', name: 'App' },
  { type: 'url', name: 'Website' },
  { type: 'chromeTab', name: 'Chrome tab' },
  { type: 'keys', name: 'Shortcut' },
];

type Apps = { state: 'loading' } | { state: 'ready'; list: AppEntry[] } | { state: 'failed'; message: string };

function describe(l: Launcher, apps: Apps): string {
  const { target } = l;
  switch (target.type) {
    case 'app': {
      const name = apps.state === 'ready' ? apps.list.find((a) => a.appId === target.appId)?.name : undefined;
      return name ?? (l.available ? 'App' : 'App, not installed');
    }
    case 'url':
      return target.url || 'Website';
    case 'chromeTab':
      return 'New Chrome tab';
    case 'keys':
      return PRESETS.find((p) => p.id === target.preset)?.name ?? 'Shortcut';
    case 'command':
      return 'Defined on the PC';
  }
}

export function Editor({ onClose }: { onClose(): void }) {
  const controller = useController();
  const [original] = useState(() => controller.deck.get().launchers);
  const [draft, setDraft] = useState(original);
  const [selected, setSelected] = useState(0);
  const [picking, setPicking] = useState(false);
  const [apps, setApps] = useState<Apps>({ state: 'loading' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [round, setRound] = useState(0);

  useEffect(() => {
    let live = true;
    setApps({ state: 'loading' });
    controller.client.getApps().then(
      (list) => live && setApps({ state: 'ready', list }),
      (e: Error) => live && setApps({ state: 'failed', message: e.message }),
    );
    return () => {
      live = false;
    };
  }, [controller, round]);

  const change = (next: Launcher[], select = selected) => {
    setDraft(next);
    setSelected(Math.min(select, Math.max(0, next.length - 1)));
    setError('');
  };
  const patch = (fields: Partial<Launcher>) =>
    change(draft.map((l, i) => (i === selected ? { ...l, available: true, ...fields } : l)));
  const pick = (index: number) => {
    setSelected(index);
    setPicking(false);
    setError('');
  };

  const save = async () => {
    const problem = listError(draft, original);
    if (problem) {
      pick(problem.index);
      setError(problem.message);
      return;
    }
    setBusy(true);
    try {
      await controller.client.putLaunchers(draft);
      onClose(); // the agent broadcasts the saved list
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const current = draft[selected];
  return (
    <section className="sheet editor" aria-label="Edit launchers">
      <div className="bar">
        <h1>Edit launchers</h1>
        <p className="problem" role="alert">{error}</p>
        <button className="plain" disabled={busy} onClick={onClose}>Cancel</button>
        <button className="primary" disabled={busy} onClick={() => void save()}>{busy ? 'Saving…' : 'Save'}</button>
      </div>

      <ol className="slots">
        {draft.map((l, i) => (
          <li key={l.id} data-on={i === selected || undefined}>
            <button className="slot" aria-pressed={i === selected} onClick={() => pick(i)}>
              <Icon name={l.icon} />
              <span>{l.label || 'New launcher'}<small>{describe(l, apps)}</small></span>
            </button>
            <button className="tool" aria-label={`Move ${l.label} up`} disabled={i === 0} onClick={() => change(move(draft, i, i - 1), i - 1)}>
              <Icon name="up" size={24} />
            </button>
            <button className="tool" aria-label={`Move ${l.label} down`} disabled={i === draft.length - 1} onClick={() => change(move(draft, i, i + 1), i + 1)}>
              <Icon name="down" size={24} />
            </button>
            <button className="tool" aria-label={`Remove ${l.label}`}
              onClick={() => {
                setPicking(false);
                change(draft.filter((_, k) => k !== i), i < selected ? selected - 1 : selected);
              }}>
              <Icon name="close" size={24} />
            </button>
          </li>
        ))}
        {draft.length < MAX_LAUNCHERS && (
          <li>
            <button className="slot add"
              onClick={() => {
                setPicking(false);
                change([...draft, newLauncher(draft)], draft.length);
              }}>
              <Icon name="plus" /><span>Add launcher</span>
            </button>
          </li>
        )}
      </ol>

      <div className="pane">
        {!current ? (
          <p className="hint">Add a launcher to get started.</p>
        ) : picking && current.target.type === 'app' ? (
          <AppPicker apps={apps} chosen={current.target.appId} onBack={() => setPicking(false)} onRetry={() => setRound((n) => n + 1)}
            onPick={(app) => {
              // Name the tile after the app, unless the user named it themselves.
              const auto = apps.state === 'ready' && apps.list.some((a) => clip(a.name) === current.label);
              patch({ target: { type: 'app', appId: app.appId }, ...((!current.label || auto) && { label: clip(app.name) }) });
              setPicking(false);
            }} />
        ) : (
          <Details key={current.id} launcher={current} apps={apps} onPatch={patch} onPickApp={() => setPicking(true)} />
        )}
      </div>
    </section>
  );
}

const clip = (name: string) => [...name].slice(0, MAX_LABEL).join('').trim();

function Details({ launcher, apps, onPatch, onPickApp }: {
  launcher: Launcher; apps: Apps; onPatch(fields: Partial<Launcher>): void; onPickApp(): void;
}) {
  const { target } = launcher;
  if (target.type === 'command') {
    return (
      <div className="fixed">
        <h2>{launcher.label}</h2>
        <p>Defined on the PC. This launcher runs a program, so it can only be changed in IceDeck’s config file there. You can still move or remove it.</p>
      </div>
    );
  }
  const choose = (type: Target['type']) => {
    if (type === target.type) return;
    if (type === 'app') onPatch({ target: { type, appId: '' } });
    if (type === 'url') onPatch({ target: { type, url: 'https://' } });
    if (type === 'chromeTab') onPatch({ target: { type } });
    if (type === 'keys') onPatch({ target: { type, preset: 'screenshot' } });
  };
  const urlProblem = target.type === 'url' && target.url !== 'https://' ? launcherError({ ...launcher, label: 'x' }) : null;
  const appName = target.type === 'app' && apps.state === 'ready' ? apps.list.find((a) => a.appId === target.appId)?.name : undefined;
  return (
    <>
      <label className="field">
        <span className="k">Name</span>
        <input value={launcher.label} maxLength={MAX_LABEL} placeholder="Up to 20 characters" autoComplete="off" autoCorrect="off"
          spellCheck={false} enterKeyHint="done" onChange={(e) => onPatch({ label: e.target.value })}
          onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
      </label>
      <div className="k gap">Opens</div>
      <div className="seg" role="group" aria-label="Opens">
        {KINDS.map((k) => <button key={k.type} aria-pressed={k.type === target.type} onClick={() => choose(k.type)}>{k.name}</button>)}
      </div>
      <div className="target">
        {target.type === 'app' && (
          <button className="choose" onClick={onPickApp}>
            <span>{appName ?? (target.appId || !launcher.available ? 'This app is not installed' : 'Choose an app')}</span>
            <Icon name="search" size={22} />
          </button>
        )}
        {target.type === 'url' && (
          <label className="field">
            <input type="url" inputMode="url" aria-label="Web address" value={target.url} maxLength={MAX_URL} autoCapitalize="none" autoComplete="off"
              autoCorrect="off" spellCheck={false} enterKeyHint="done" aria-invalid={urlProblem !== null}
              onChange={(e) => onPatch({ target: { type: 'url', url: e.target.value } })}
              onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
            <small data-bad={urlProblem !== null || undefined}>{urlProblem ?? 'Opens in the PC’s default browser.'}</small>
          </label>
        )}
        {target.type === 'chromeTab' && <p className="hint">Opens a new tab in Google Chrome.</p>}
        {target.type === 'keys' && (
          <div className="grid2" role="group" aria-label="Shortcut">
            {PRESETS.map((p) => (
              <button key={p.id} aria-pressed={p.id === target.preset} onClick={() => onPatch({ target: { type: 'keys', preset: p.id } })}>{p.name}</button>
            ))}
          </div>
        )}
      </div>
      <div className="k iconk">Icon</div>
      <div className="icons" role="group" aria-label="Icon">
        {ICONS.map((name) => (
          <button key={name} aria-label={name} aria-pressed={name === launcher.icon} onClick={() => onPatch({ icon: name })}><Icon name={name} /></button>
        ))}
      </div>
    </>
  );
}

function AppPicker({ apps, chosen, onBack, onPick, onRetry }: {
  apps: Apps; chosen: string; onBack(): void; onPick(app: AppEntry): void; onRetry(): void;
}) {
  const [query, setQuery] = useState('');
  const found = useMemo(() => {
    const words = query.trim().toLowerCase();
    return apps.state === 'ready' ? apps.list.filter((a) => a.name.toLowerCase().includes(words)) : [];
  }, [apps, query]);
  return (
    <div className="picker">
      <div className="find">
        <label className="field">
          <input type="text" aria-label="Search apps" placeholder="Search apps" value={query} autoCapitalize="none" autoComplete="off"
            autoCorrect="off" spellCheck={false} enterKeyHint="search" onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()} />
        </label>
        <button className="tool" aria-label="Close the app list" onClick={onBack}><Icon name="close" size={24} /></button>
      </div>
      <div className="scroll">
        {apps.state === 'loading' && <p className="hint">Reading the apps on the PC…</p>}
        {apps.state === 'failed' && <><p className="hint">{apps.message}</p><button className="plain" onClick={onRetry}>Try again</button></>}
        {apps.state === 'ready' && found.length === 0 && <p className="hint">No app matches that.</p>}
        {found.map((a) => (
          <button key={a.appId} className="entry" aria-pressed={a.appId === chosen} onClick={() => onPick(a)}><span>{a.name}</span></button>
        ))}
      </div>
    </div>
  );
}

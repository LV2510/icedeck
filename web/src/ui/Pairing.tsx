import { useEffect, useRef, useState } from 'react';
import type { PairError } from '../protocol/pairing';
import { useStore } from '../state/store';
import { useController } from './context';
import { Icon } from './icons';

const LENGTH = 6;
const DIGITS = ['1', '2', '3', '4', '5', '6', '7', '8', '9'];

export function Pairing() {
  const controller = useController();
  const deviceName = useStore(controller.settings, (s) => s.deviceName);
  const notice = useStore(controller.ui, (u) => u.notice);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<PairError | null>(null);
  const [lockedUntil, setLockedUntil] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const locked = lockedUntil > now;
  const secondsLeft = Math.ceil((lockedUntil - now) / 1000);
  const blocked = busy || locked;

  useEffect(() => {
    if (!locked) return;
    const timer = setInterval(() => setNow(Date.now()), 250);
    return () => clearInterval(timer);
  }, [locked]);

  const submit = async (full: string) => {
    setBusy(true);
    const result = await controller.pair(full);
    if (result.ok) return; // this screen is replaced
    setBusy(false);
    setCode('');
    setError(result.error);
    if (result.error.kind === 'locked') {
      setNow(Date.now());
      setLockedUntil(Date.now() + result.error.retryAfter * 1000);
    }
  };

  const press = (key: string) => {
    if (blocked) return;
    if (key === 'back') {
      setCode(code.slice(0, -1));
      return;
    }
    if (code.length >= LENGTH) return;
    const next = code + key;
    setError(null);
    setCode(next);
    if (next.length === LENGTH) void submit(next);
  };

  // Desktop browsers: allow typing the code on a real keyboard.
  const latest = useRef(press);
  useEffect(() => {
    latest.current = press;
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.metaKey || e.ctrlKey || e.altKey) return;
      if (/^[0-9]$/.test(e.key)) latest.current(e.key);
      if (e.key === 'Backspace') latest.current('back');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  let status = notice;
  if (busy) status = 'Pairing…';
  else if (locked) status = `Too many wrong codes. Try again in ${secondsLeft} s with a new code from the PC.`;
  else if (error?.kind === 'locked') status = 'You can try again now. Use the new code shown on the PC.';
  else if (error) status = error.message;
  const bad = !busy && (locked || (error !== null && error.kind !== 'locked'));

  return (
    <section className="pairing" aria-label="Pair with your PC">
      <div className="left">
        <h1>Pair with your PC</h1>
        <p className="lead">Enter the 6-digit code that IceDeck shows on the PC.</p>
        <div className="cells num" role="img" aria-label={`${code.length} of ${LENGTH} digits entered`}>
          {Array.from({ length: LENGTH }, (_, i) => (
            <div key={i} className="cell" data-next={(!blocked && i === code.length) || undefined}>{code[i] ?? ''}</div>
          ))}
        </div>
        <p className="status num" data-bad={bad || undefined} role="status">{status}</p>
        <label className="field">
          <span className="k">Name of this device</span>
          <input value={deviceName} maxLength={40} autoComplete="off" autoCorrect="off" spellCheck={false} enterKeyHint="done"
            onChange={(e) => controller.updateSettings({ deviceName: e.target.value })}
            onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
            onBlur={() => !deviceName.trim() && controller.updateSettings({ deviceName: 'iPad' })} />
        </label>
      </div>
      <div className="keypad num" data-off={blocked || undefined}>
        {DIGITS.map((d) => <button key={d} disabled={blocked} onClick={() => press(d)}>{d}</button>)}
        <i />
        <button disabled={blocked} onClick={() => press('0')}>0</button>
        <button className="bare" aria-label="Delete last digit" disabled={blocked || !code} onClick={() => press('back')}>
          <Icon name="back" size={32} />
        </button>
      </div>
    </section>
  );
}

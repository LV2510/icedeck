import { useState } from 'react';
import { HOT_MAX, MIN_GAP, VOLUME_STEPS, WARM_MIN } from '../state/settings';
import { useStore } from '../state/store';
import { useController, useDeck } from './context';
import { Icon } from './icons';
import { useRepeat } from './touch';

function Stepper({ label, value, min, max, onChange }: {
  label: string; value: number; min: number; max: number; onChange(v: number): void;
}) {
  const less = useRepeat(() => value > min && onChange(value - 1));
  const more = useRepeat(() => value < max && onChange(value + 1));
  return (
    <div className="stepper">
      <div>
        <div className="k">{label}</div>
        <div className="v num">{value}<small>°C</small></div>
      </div>
      <button className="rnd" aria-label={`${label}, lower`} disabled={value <= min} {...less}><Icon name="minus" /></button>
      <button className="rnd" aria-label={`${label}, higher`} disabled={value >= max} {...more}><Icon name="plus" /></button>
    </div>
  );
}

export function SettingsScreen({ onClose }: { onClose(): void }) {
  const controller = useController();
  const settings = useStore(controller.settings, (s) => s);
  const host = useDeck((s) => s.host);
  const version = useDeck((s) => s.version);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const update = controller.updateSettings.bind(controller);
  const forget = () => {
    setBusy(true);
    void controller.forget();
  };

  return (
    <section className="sheet" aria-label="Settings">
      <div className="bar">
        <h1>Settings</h1>
        <button className="primary" onClick={onClose}>Done</button>
      </div>
      <div className="col a">
        <label className="field">
          <span className="k">Name of this device</span>
          <input value={settings.deviceName} maxLength={40} autoComplete="off" autoCorrect="off" spellCheck={false} enterKeyHint="done"
            onChange={(e) => update({ deviceName: e.target.value })}
            onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
            onBlur={() => !settings.deviceName.trim() && update({ deviceName: 'iPad' })} />
          <small>The PC sees a new name the next time you pair.</small>
        </label>
        <hr />
        <Stepper label="GPU is warm from" value={settings.warm} min={WARM_MIN} max={settings.hot - MIN_GAP} onChange={(warm) => update({ warm })} />
        <Stepper label="GPU is hot from" value={settings.hot} min={settings.warm + MIN_GAP} max={HOT_MAX} onChange={(hot) => update({ hot })} />
        <hr />
        <div className="k">Volume step</div>
        <div className="seg" role="group" aria-label="Volume step">
          {VOLUME_STEPS.map((step) => (
            <button key={step} aria-pressed={settings.volumeStep === step} onClick={() => update({ volumeStep: step })}>{step}%</button>
          ))}
        </div>
      </div>
      <div className="col b">
        <div className="k">PC</div>
        <div className="v">{host || '—'}</div>
        <div className="k gap">Agent version</div>
        <div className="v num">{version || '—'}</div>
        <hr />
        {asking ? (
          <div className="ask" role="alertdialog" aria-label="Forget this PC?">
            <h2>Forget {host || 'this PC'}?</h2>
            <p>This iPad stops working with the PC until you pair it again.</p>
            <div className="row">
              <button className="plain" disabled={busy} onClick={() => setAsking(false)}>Keep</button>
              <button className="danger" disabled={busy} onClick={forget}>{busy ? 'Forgetting…' : 'Forget'}</button>
            </div>
          </div>
        ) : (
          <button className="danger wide" onClick={() => setAsking(true)}>Forget this PC</button>
        )}
      </div>
    </section>
  );
}

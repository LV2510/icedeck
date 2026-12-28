import { memo, useEffect, useRef, useState } from 'react';
import type { Launcher } from '../protocol/types';
import { mediaPosition, shownMedia, shownMicMuted, shownMuted, shownPlaying, shownVolume } from '../state/deck';
import { useController, useDeck } from './context';
import { Icon } from './icons';
import { useHold, useRepeat } from './touch';

interface Online {
  online: boolean;
}

function Progress() {
  const controller = useController();
  const playing = useDeck(shownPlaying);
  useDeck((s) => s.mediaAt); // a new anchor also redraws the line
  const [, redraw] = useState(0);
  useEffect(() => {
    if (!playing) return;
    const timer = setInterval(() => redraw((n) => n + 1), 1000);
    return () => clearInterval(timer);
  }, [playing]);
  const state = controller.deck.get();
  const duration = shownMedia(state)?.duration;
  // Without a connection the last known position stays put.
  const position = mediaPosition(state, state.link === 'online' ? Date.now() : state.mediaAt);
  const part = duration && position !== null ? Math.min(1, position / duration) : 0;
  return <div className="track"><i style={{ transform: `scaleX(${part.toFixed(4)})` }} /></div>;
}

function NowPlaying({ online }: Online) {
  const controller = useController();
  const title = useDeck((s) => shownMedia(s)?.title);
  const artist = useDeck((s) => shownMedia(s)?.artist);
  const has = title !== undefined;
  const playing = useDeck(shownPlaying);
  const known = useDeck((s) => s.audio !== null);
  const off = !online || !has;
  return (
    <div style={{ top: 0 }}>
      <div className="now">
        {has ? (
          <div className="song">
            <h2>{title || 'Untitled'}</h2>
            {artist && <p>{artist}</p>}
          </div>
        ) : (
          <div className="song quiet"><h2>{known ? 'Nothing playing' : '—'}</h2></div>
        )}
        <div className="tp">
          <button aria-label="Previous" disabled={off} onClick={() => controller.skip('previous')}><Icon name="previous" /></button>
          <button className="play" aria-label={playing ? 'Pause' : 'Play'} disabled={off} onClick={() => controller.playPause()}>
            <Icon name={playing ? 'pause' : 'play'} size={38} />
          </button>
          <button aria-label="Next" disabled={off} onClick={() => controller.skip('next')}><Icon name="next" /></button>
        </div>
      </div>
      <Progress />
    </div>
  );
}

function Sound({ online }: Online) {
  const controller = useController();
  const volume = useDeck(shownVolume);
  const muted = useDeck(shownMuted);
  const micMuted = useDeck(shownMicMuted);
  const mic = useDeck((s) => s.audio?.mic.available ?? false);
  const known = useDeck((s) => s.audio !== null);
  const minus = useRepeat(() => controller.stepVolume(-1));
  const plus = useRepeat(() => controller.stepVolume(1));
  const off = !online || volume === null;
  return (
    <div style={{ top: 133 }} data-muted={muted || undefined}>
      <div className="volrow">
        <div>
          <div className="k">Volume</div>
          {volume === null
            ? <div className="vol num na">—</div>
            : <div className="vol num">{volume}<small>%</small></div>}
        </div>
        <div className="pair">
          <button className="rnd" aria-label="Volume down" disabled={off} {...minus}><Icon name="minus" /></button>
          <button className="rnd" aria-label="Volume up" disabled={off} {...plus}><Icon name="plus" /></button>
        </div>
      </div>
      <div className="track level"><i style={{ transform: `scaleX(${(volume ?? 0) / 100})` }} /></div>
      <div className="togs">
        <button className="tog" aria-pressed={muted} disabled={off} onClick={() => controller.toggleMute()}>
          <Icon name="speaker" slash /><span>{muted ? 'Muted' : 'Mute off'}</span>
        </button>
        <button className="tog" aria-pressed={mic && micMuted} disabled={!online || !mic} onClick={() => controller.toggleMic()}>
          <Icon name="mic" slash /><span>{known && !mic ? 'No microphone' : micMuted ? 'Mic muted' : 'Mic on'}</span>
        </button>
      </div>
    </div>
  );
}

const CONFIRM_MS = 1200;

const Tile = memo(function Tile({ launcher, online }: Online & { launcher: Launcher }) {
  const controller = useController();
  const [phase, setPhase] = useState<'idle' | 'busy' | 'done'>('idle');
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const alive = useRef(false);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
      clearTimeout(timer.current);
    };
  }, []);
  const tap = async () => {
    if (phase === 'busy') return;
    clearTimeout(timer.current);
    setPhase('busy');
    const ok = await controller.launch(launcher);
    if (!alive.current) return;
    setPhase(ok ? 'done' : 'idle');
    if (ok) timer.current = setTimeout(() => setPhase('idle'), CONFIRM_MS);
  };
  return (
    <button className="app" data-phase={phase} data-missing={!launcher.available || undefined}
      disabled={!online || !launcher.available} onClick={() => void tap()}>
      <Icon name={phase === 'done' ? 'check' : launcher.icon} />
      <span>{launcher.label}</span>
    </button>
  );
});

function Launch({ online, onEdit }: Online & { onEdit(): void }) {
  const launchers = useDeck((s) => s.launchers);
  const known = useDeck((s) => s.audio !== null);
  return (
    <div style={{ top: 322 }}>
      <div className="lhead">
        <div className="k">Launch</div>
        <button className="edit" disabled={!online} onClick={onEdit}><Icon name="edit" size={20} />Edit</button>
      </div>
      {launchers.length === 0 && known
        ? <p className="hint">No launchers yet. Tap Edit to add some.</p>
        : <div className="apps">{launchers.slice(0, 6).map((l) => <Tile key={l.id} launcher={l} online={online} />)}</div>}
    </div>
  );
}

function HoldButton({ label, calm, disabled, onHold }: { label: string; calm?: boolean; disabled: boolean; onHold(): void }) {
  const hold = useHold(onHold);
  return (
    <button className={calm ? 'calm' : undefined} disabled={disabled} aria-description="Press and hold for one second" {...hold}>
      <span>{label}<small>Hold</small></span>
    </button>
  );
}

function PowerRow({ online }: Online) {
  const controller = useController();
  const pending = useDeck((s) => s.power.pending !== null);
  const off = !online || pending;
  return (
    <div className="power" style={{ top: 598 }}>
      <button className="lock" disabled={!online} onClick={() => void controller.lock()}><Icon name="lock" size={24} />Lock</button>
      <div className="risk">
        <HoldButton label="Sleep" calm disabled={off} onHold={() => void controller.power('sleep')} />
        <HoldButton label="Restart" disabled={off} onHold={() => void controller.power('restart')} />
        <HoldButton label="Shut down" disabled={off} onHold={() => void controller.power('shutdown')} />
      </div>
    </div>
  );
}

export const Controls = memo(function Controls({ online, onEdit }: Online & { onEdit(): void }) {
  return (
    <section className="ctl" data-off={!online || undefined} aria-label="Controls">
      <NowPlaying online={online} />
      <hr style={{ top: 109 }} />
      <Sound online={online} />
      <hr style={{ top: 311 }} />
      <Launch online={online} onEdit={onEdit} />
      <hr style={{ top: 574 }} />
      <PowerRow online={online} />
    </section>
  );
});

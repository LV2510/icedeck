import { memo } from 'react';
import type { Sample } from '../protocol/types';
import { useStore } from '../state/store';
import { useController, useDeck } from './context';
import { rate, size } from './format';
import { niceMax, shape } from './graph';

function History({ ring, width, floor, y, slots, dot, thin }: {
  ring: readonly Sample[]; width: number; floor: number; y: (v: number) => number; slots?: number; dot: number; thin?: boolean;
}) {
  const s = shape(ring, width, floor, y, slots);
  return (
    <>
      <path d={s.area} fill="url(#area)" stroke="none" />
      <path className={thin ? 'ln thin' : 'ln'} d={s.line} />
      <circle className="end" cx={width} cy={s.end?.y ?? 0} r={s.end ? dot : 0} />
    </>
  );
}

const level = (t: number, warm: number, hot: number) => (t >= hot ? 'hot' : t >= warm ? 'warm' : 'normal');

function Gpu() {
  const usage = useDeck((s) => s.stats?.gpu?.usage ?? null);
  const temp = useDeck((s) => s.stats?.gpu?.temp ?? null);
  const settings = useStore(useController().settings, (s) => s);
  const heat = temp === null ? 'normal' : level(temp, settings.warm, settings.hot);
  return (
    <div className="g3" style={{ top: 0 }}>
      <div>
        <div className="k">GPU usage</div>
        {usage === null ? <div className="big na">—</div> : <div className="big">{usage}<small>%</small></div>}
      </div>
      <div>
        <div className="k">GPU temperature</div>
        {temp === null
          ? <div className="big na">—</div>
          : <div className="big" data-heat={heat}>{Math.round(temp)}<small>°C</small></div>}
      </div>
      <div className="temp">
        <TempMeter temp={temp} warm={settings.warm} hot={settings.hot} heat={heat} />
      </div>
    </div>
  );
}

const METER = 178;

function TempMeter({ temp, warm, hot, heat }: { temp: number | null; warm: number; hot: number; heat: string }) {
  const low = 30;
  const high = Math.max(90, hot + 10);
  const x = (t: number) => ((Math.min(high, Math.max(low, t)) - low) * METER) / (high - low);
  const warmX = x(warm);
  const hotX = x(hot);
  const at = temp === null ? 0 : x(temp);
  // The three zones with 2 px gaps, and the part of each that is filled.
  const zones: [number, number][] = [[0, warmX - 2], [warmX, hotX - 2], [hotX, METER]];
  const filled = zones.filter(([from]) => at > from).map(([from, to]) => `M${from} 10H${Math.min(at, to).toFixed(1)}`).join('');
  return (
    <svg className="graph" width={METER} height="36" viewBox={`0 0 ${METER} 36`} role="img"
      aria-label={temp === null ? 'No temperature' : `${Math.round(temp)} °C, ${heat}`}>
      <g strokeWidth="4" strokeLinecap="butt">
        <path className="rail" d={`M0 10H${warmX - 2}M${warmX} 10H${hotX - 2}`} />
        <path className="rail-hot" d={`M${hotX} 10H${METER}`} />
        <path className="fill" data-heat={heat} d={filled} />
      </g>
      <circle className="end" data-heat={heat} cx={at} cy="10" r={temp === null ? 0 : 5} />
      <text x="0" y="33">Normal</text>
      <text x={Math.min(118, Math.max(50, warmX))} y="33">Warm</text>
      <text x={METER} y="33" textAnchor="end">Hot</text>
    </svg>
  );
}

const usageY = (v: number) => 156 - v * 1.38;

function GpuGraph() {
  const ring = useDeck((s) => s.history.gpu);
  const missing = useDeck((s) => s.stats !== null && s.stats.gpu === null);
  return (
    <svg className="graph" style={{ top: 128 }} width="584" height="160" viewBox="0 0 584 160" role="img" aria-label="GPU usage history">
      <path className="grid" d="M0 18H584M0 87H584M0 156H584" />
      <text x="0" y="12">100%</text>
      <text x="0" y="81">50%</text>
      {missing
        ? <text className="none" x="292" y="126" textAnchor="middle">No supported GPU found</text>
        : <History ring={ring} width={578} floor={156} y={usageY} dot={4.5} />}
    </svg>
  );
}

function Track({ part }: { part: number | null }) {
  const scale = part === null ? 0 : Math.min(1, Math.max(0, part));
  return <div className="track"><i style={{ transform: `scaleX(${scale.toFixed(4)})` }} /></div>;
}

const Missing = ({ note }: { note: string }) => <div className="v na">—<small>{note}</small></div>;

const CPU_SLOTS = 24;

function Cpu() {
  const cpu = useDeck((s) => s.stats?.cpu ?? null);
  const ring = useDeck((s) => s.history.cpu);
  const max = Math.max(30, ...ring.slice(-CPU_SLOTS).map((v) => v ?? 0));
  return (
    <div className="cpu">
      <div className="k">CPU</div>
      {cpu === null ? <Missing note="Unavailable" /> : (
        <>
          <div className="v">{cpu}<small className="p">%</small></div>
          <svg className="graph" width="78" height="30" viewBox="0 0 78 30" role="img" aria-label="CPU history">
            <History ring={ring} width={74} floor={30} y={(v) => 28 - (v / max) * 24} slots={CPU_SLOTS} dot={3} thin />
          </svg>
        </>
      )}
      <Track part={cpu === null ? null : cpu / 100} />
    </div>
  );
}

function Memory() {
  const used = useDeck((s) => s.stats?.gpu?.vramUsed ?? null);
  const total = useDeck((s) => s.stats?.gpu?.vramTotal ?? null);
  const ram = useDeck((s) => s.stats?.ram ?? null);
  const vram = used !== null && total !== null && total > 0;
  return (
    <div className="g3" style={{ top: 335 }}>
      <div>
        <div className="k">VRAM</div>
        {vram ? <div className="v">{used.toFixed(1)}<small>/ {size(total)} GB</small></div> : <Missing note="Unavailable" />}
        <Track part={vram ? used / total : null} />
      </div>
      <Cpu />
      <div>
        <div className="k">RAM</div>
        {ram ? <div className="v">{ram.used.toFixed(1)}<small>/ {size(ram.total)} GB</small></div> : <Missing note="Unavailable" />}
        <Track part={ram && ram.used / ram.total} />
      </div>
    </div>
  );
}

const BARS = 18;
const bars = (from: number, to: number) => {
  let d = '';
  for (let i = from; i < to; i++) d += `M${(2 + i * (174 / 17)).toFixed(1)} 68V${(60 - i * 3.4).toFixed(1)}`;
  return d;
};

function WifiStat() {
  const wifi = useDeck((s) => s.stats?.wifi ?? null);
  const known = useDeck((s) => s.stats !== null);
  const signal = wifi?.connected ? wifi.signal : null;
  const lit = signal === null ? 0 : Math.round((signal / 100) * BARS);
  let link = '';
  if (wifi?.connected) {
    link = [wifi.band, wifi.rate === null ? null : `${Math.round(wifi.rate)} Mbps`].filter(Boolean).join(' · ') || 'Connected';
  } else if (known) {
    link = wifi ? 'Not connected' : 'Unavailable';
  }
  return (
    <div>
      <div className="k">Wi-Fi</div>
      {signal === null ? <Missing note={'\u00a0'} /> : <div className="v">{signal}<small className="p">%</small></div>}
      <svg className="graph" style={{ marginTop: 25 }} width="178" height="68" viewBox="0 0 178 68" role="img"
        aria-label={signal === null ? 'No signal' : `Signal strength ${signal}%`}>
        <g strokeWidth="4" strokeLinecap="butt">
          <path className="lit" d={bars(0, lit)} />
          <path className="rail" d={bars(lit, BARS)} />
        </g>
      </svg>
      <div className="link">{link}</div>
    </div>
  );
}

function NetStat({ up }: { up?: boolean }) {
  const value = useDeck((s) => (up ? s.stats?.net?.up : s.stats?.net?.down) ?? null);
  return (
    <div>
      <div className="k key">
        <svg width="22" height="6" viewBox="0 0 22 6"><path className={up ? 'ln up' : 'ln'} d="M1 3H21" /></svg>
        Network {up ? 'up' : 'down'}
      </div>
      {value === null ? <Missing note="Unavailable" /> : <div className="v">{rate(value)}<small>Mbps</small></div>}
    </div>
  );
}

function NetGraph() {
  const down = useDeck((s) => s.history.netDown);
  const up = useDeck((s) => s.history.netUp);
  const max = niceMax([...down, ...up], 2);
  const y = (v: number) => 122 - (Math.max(0, v) / max) * 102;
  const second = shape(up, 375, 122, y);
  return (
    <svg className="graph" style={{ left: 202.67, top: 529 }} width="381" height="125" viewBox="0 0 381 125" role="img"
      aria-label="Network history, down and up">
      <path className="grid" d="M0 20H381M0 71H381M0 122H381" />
      <text x="0" y="14">{max}</text>
      <text x="0" y="65">{max / 2}</text>
      <History ring={down} width={375} floor={122} y={y} dot={4.5} />
      <path className="ln up" d={second.line} />
      <circle className="end up" cx="375" cy={second.end?.y ?? 0} r={second.end ? 3 : 0} />
    </svg>
  );
}

export const StatsPanel = memo(function StatsPanel({ online }: { online: boolean }) {
  return (
    <section className="stats num" data-off={!online || undefined} aria-label="PC status">
      <svg width="0" height="0" aria-hidden="true">
        <defs>
          <linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#A5DCF7" stopOpacity=".22" />
            <stop offset="1" stopColor="#A5DCF7" stopOpacity="0" />
          </linearGradient>
        </defs>
      </svg>
      <Gpu />
      <GpuGraph />
      <hr style={{ top: 311 }} />
      <Memory />
      <hr style={{ top: 435 }} />
      <div className="g3" style={{ top: 457 }}>
        <WifiStat />
        <NetStat />
        <NetStat up />
      </div>
      <NetGraph />
    </section>
  );
});

import { memo, useEffect, useState } from 'react';
import { isOnline } from '../state/deck';
import { Controls } from './Controls';
import { useDeck } from './context';
import { clockText, dateText } from './format';
import { Icon } from './icons';
import { StatsPanel } from './StatsPanel';

function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    // Wake up just after each minute boundary.
    const timer = setTimeout(() => setNow(new Date()), 60_000 - (Date.now() % 60_000) + 20);
    const refresh = () => setNow(new Date());
    document.addEventListener('visibilitychange', refresh);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [now]);
  return (
    <>
      <div className="clock num">{clockText(now)}</div>
      <div className="date">{dateText(now)}</div>
    </>
  );
}

function Connection() {
  const link = useDeck((s) => s.link);
  const host = useDeck((s) => s.host);
  const text = {
    connecting: 'Connecting…',
    online: host ? `Connected · ${host}` : 'Connected',
    reconnecting: 'Reconnecting…',
    refused: 'The PC refused the connection',
  }[link];
  return (
    <div className="conn" data-link={link} role="status">
      <i />
      <span>{text}</span>
    </div>
  );
}

interface Props {
  onEdit(): void;
  onSettings(): void;
}

export const Dashboard = memo(function Dashboard({ onEdit, onSettings }: Props) {
  const online = useDeck(isOnline);
  return (
    <>
      <header>
        <Clock />
        <Connection />
        <button className="gear" aria-label="Settings" onClick={onSettings}>
          <Icon name="gear" />
        </button>
      </header>
      <StatsPanel online={online} />
      <Controls online={online} onEdit={onEdit} />
    </>
  );
});

import { useController, useDeck } from './context';

const COUNTDOWN = 10;

export function PowerBanner() {
  const controller = useController();
  const { pending, secondsLeft } = useDeck((s) => s.power);
  if (!pending) return null;
  return (
    <div className="banner" role="alert">
      <div className="num">
        <h2>{pending === 'restart' ? 'Restarting' : 'Shutting down'} in {secondsLeft} s</h2>
        <p>Unsaved work on the PC may be lost.</p>
      </div>
      <button className="cancel" onClick={() => void controller.cancelPower()}>Cancel</button>
      <div className="track"><i style={{ transform: `scaleX(${Math.min(1, secondsLeft / COUNTDOWN)})` }} /></div>
    </div>
  );
}

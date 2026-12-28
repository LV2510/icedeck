import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import type { Controller } from '../state/controller';
import { useStore } from '../state/store';
import { ControllerContext } from './context';
import { Dashboard } from './Dashboard';
import { Editor } from './Editor';
import { Pairing } from './Pairing';
import { PowerBanner } from './PowerBanner';
import { SettingsScreen } from './SettingsScreen';

const WIDTH = 1080;
const HEIGHT = 810;

/** The fixed 1080 x 810 canvas, scaled as one piece to fit the viewport. */
function Stage({ children }: { children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    let width = 0;
    const fit = () => {
      // An on-screen keyboard changes only the height; do not shrink the UI for it.
      const typing = document.activeElement instanceof HTMLInputElement;
      if (typing && window.innerWidth === width) return;
      width = window.innerWidth;
      const scale = Math.min(width / WIDTH, window.innerHeight / HEIGHT);
      const x = Math.round((width - WIDTH * scale) / 2);
      const y = Math.round((window.innerHeight - HEIGHT * scale) / 2);
      ref.current!.style.transform = scale === 1 && !x && !y ? 'none' : `translate(${x}px,${y}px) scale(${scale})`;
    };
    const later = () => setTimeout(fit, 50);
    fit();
    window.addEventListener('resize', fit);
    document.addEventListener('focusout', later);
    return () => {
      window.removeEventListener('resize', fit);
      document.removeEventListener('focusout', later);
    };
  }, []);
  return <main ref={ref} className="frame">{children}</main>;
}

function Toast({ controller }: { controller: Controller }) {
  const toast = useStore(controller.ui, (u) => u.toast);
  return (
    <div className="toasts" role="status">
      {toast && <div key={toast.id} className="toast">{toast.text}</div>}
    </div>
  );
}

export function App({ controller }: { controller: Controller }) {
  const paired = useStore(controller.ui, (u) => u.paired);
  const [view, setView] = useState<'dashboard' | 'editor' | 'settings'>('dashboard');
  const home = useCallback(() => setView('dashboard'), []);
  const edit = useCallback(() => setView('editor'), []);
  const settings = useCallback(() => setView('settings'), []);
  useEffect(() => {
    if (!paired) setView('dashboard');
  }, [paired]);

  return (
    <ControllerContext value={controller}>
      <Stage>
        {!paired ? (
          <Pairing />
        ) : (
          <>
            {view === 'dashboard' && <Dashboard onEdit={edit} onSettings={settings} />}
            {view === 'editor' && <Editor onClose={home} />}
            {view === 'settings' && <SettingsScreen onClose={home} />}
            <PowerBanner />
          </>
        )}
        <Toast controller={controller} />
      </Stage>
    </ControllerContext>
  );
}

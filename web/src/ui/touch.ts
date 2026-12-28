import { useEffect, useRef, type KeyboardEvent, type PointerEvent } from 'react';

/** Page-wide touch behaviour: no rubber-banding, no pinch, :active enabled on iOS. */
export function guardTouch(): void {
  const block = (e: Event) => e.preventDefault();
  document.addEventListener('touchstart', () => {}, { passive: true });
  document.addEventListener('gesturestart', block);
  document.addEventListener('contextmenu', block);
  document.addEventListener(
    'touchmove',
    (e) => {
      const scroller = (e.target as Element | null)?.closest?.('.scroll, input');
      if (e.touches.length > 1 || !scroller) e.preventDefault();
    },
    { passive: false },
  );
  // iOS can leave the page scrolled after the keyboard closes.
  document.addEventListener('focusout', () => window.scrollTo(0, 0));
}

const REPEAT_DELAY = 400;
const REPEAT_EVERY = 130; // About 8 per second; the agent allows 20.

/** Acts on press, then keeps repeating while held. */
export function useRepeat(act: () => void) {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const latest = useRef(act);
  useEffect(() => {
    latest.current = act;
  });
  const stop = () => clearTimeout(timer.current);
  useEffect(() => stop, []);
  return {
    onPointerDown: (e: PointerEvent<HTMLButtonElement>) => {
      if (e.button !== 0) return;
      stop();
      const button = e.currentTarget;
      const again = () => {
        // A button disabled mid-press gets no pointerup, so stop here.
        if (button.disabled) return;
        latest.current();
        timer.current = setTimeout(again, REPEAT_EVERY);
      };
      latest.current();
      timer.current = setTimeout(again, REPEAT_DELAY);
    },
    onPointerUp: stop,
    onPointerCancel: stop,
    onPointerLeave: stop,
    // Keyboard and assistive technology clicks have no pointer press.
    onClick: (e: { detail: number }) => {
      if (e.detail === 0) latest.current();
    },
  };
}

export const HOLD_TIME = 1000;

/** Fires once after a full press-and-hold; letting go or sliding off cancels. */
export function useHold(act: () => void) {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const button = useRef<HTMLButtonElement>(null);
  const latest = useRef(act);
  useEffect(() => {
    latest.current = act;
  });
  const stop = () => {
    clearTimeout(timer.current);
    button.current?.classList.remove('holding');
  };
  const start = () => {
    stop();
    button.current?.classList.add('holding');
    timer.current = setTimeout(() => {
      stop();
      if (!button.current?.disabled) latest.current();
    }, HOLD_TIME);
  };
  useEffect(() => stop, []);
  return {
    ref: button,
    onPointerDown: (e: PointerEvent) => {
      if (e.button === 0) start();
    },
    onPointerMove: (e: PointerEvent) => {
      const r = button.current?.getBoundingClientRect();
      if (r && (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom)) stop();
    },
    onPointerUp: stop,
    onPointerCancel: stop,
    onPointerLeave: stop,
    onKeyDown: (e: KeyboardEvent) => {
      if (!e.repeat && (e.key === ' ' || e.key === 'Enter')) start();
    },
    onKeyUp: stop,
    onBlur: stop,
  };
}

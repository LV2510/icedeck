import type { ReactNode } from 'react';
import type { IconName } from '../protocol/types';

// Line glyphs on a 24 x 24 grid. The first six and the control glyphs are from
// docs/design/monolith-v2.html; the rest follow the same style.

const GLYPHS = {
  waveform: <path d="M4 10v4M8 6.5v11M12 9v6M16 4.5v15M20 10v4" />,
  music: <><circle cx="7" cy="17.5" r="2.8" /><circle cx="17" cy="15.5" r="2.8" /><path d="M9.8 17.5V6l10-2v11.5" /></>,
  tab: <><rect x="3" y="4.5" width="18" height="15" rx="2.5" /><path d="M3 9h18M12 11.5v5.5M9.25 14.25h5.5" /></>,
  doc: <path d="M6 3.5h8.5L19 8v12.5H6zM9.5 11h6M9.5 14h6M9.5 17h3.5" />,
  calendar: <><rect x="3.5" y="5" width="17" height="15.5" rx="2.5" /><path d="M3.5 10h17M8 3v4M16 3v4" /></>,
  capture: <><path d="M4 8.5V4h4.5M15.5 4H20v4.5M20 15.5V20h-4.5M8.5 20H4v-4.5" /><circle cx="12" cy="12" r="2.6" /></>,
  globe: <><circle cx="12" cy="12" r="8.5" /><path d="M3.5 12h17M12 3.5c5 5 5 12 0 17M12 3.5c-5 5-5 12 0 17" /></>,
  folder: <path d="M3.5 18V6.5a1.5 1.5 0 0 1 1.5-1.5h4.5l2 2.5H19A1.5 1.5 0 0 1 20.5 9v9a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 18z" />,
  terminal: <><rect x="3" y="4.5" width="18" height="15" rx="2.5" /><path d="M7 9.5l3 2.5-3 2.5M12.5 15H17" /></>,
  chat: <path d="M6 4.5h12A2.5 2.5 0 0 1 20.5 7v7a2.5 2.5 0 0 1-2.5 2.5h-6.5L7 20.5v-4H6A2.5 2.5 0 0 1 3.5 14V7A2.5 2.5 0 0 1 6 4.5z" />,
  mail: <><rect x="3" y="5" width="18" height="14" rx="2.5" /><path d="M3.8 7l8.2 6 8.2-6" /></>,
  video: <><rect x="3" y="6" width="12.5" height="12" rx="2.5" /><path d="M15.5 10.8L21 7.5v9l-5.5-3.3" /></>,
  code: <path d="M8 7.5L3.5 12 8 16.5M16 7.5l4.5 4.5-4.5 4.5M13.7 5l-3.4 14" />,
  game: <><rect x="2.5" y="7" width="19" height="11" rx="5.5" /><path d="M8 10.5v4M6 12.5h4M15 13.8v0M17.5 11.3v0" /></>,
  star: <path d="M12 3.8l2.5 5.2 5.7.8-4.1 4 1 5.7-5.1-2.7-5.1 2.7 1-5.7-4.1-4 5.7-.8z" />,
  bolt: <path d="M13.5 3.5L5.5 13.5H11.5L10.5 20.5L18.5 10.5H12.5z" />,
  camera: <><path d="M3.5 9A1.5 1.5 0 0 1 5 7.5h2.8l1.7-2.5h5l1.7 2.5H19A1.5 1.5 0 0 1 20.5 9v8.5A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z" /><circle cx="12" cy="13" r="3.3" /></>,
  note: <path d="M4 4.5h16V14l-5.5 5.5H4zM20 14h-5.5v5.5M8 9h8M8 12.5h4.5" />,
  cloud: <path d="M7 18.5a4 4 0 0 1-.5-8 5.5 5.5 0 0 1 10.7-1A4.5 4.5 0 0 1 17 18.5z" />,
  app: <><rect x="4" y="4" width="6.5" height="6.5" rx="1.8" /><rect x="13.5" y="4" width="6.5" height="6.5" rx="1.8" /><rect x="4" y="13.5" width="6.5" height="6.5" rx="1.8" /><rect x="13.5" y="13.5" width="6.5" height="6.5" rx="1.8" /></>,
} satisfies Record<IconName, ReactNode>;

const CONTROLS = {
  gear: <><circle cx="12" cy="12" r="3" /><path d="M10.4 5.3L10.5 2.7L13.5 2.7L13.6 5.3L15.7 6.1L17.5 4.4L19.6 6.5L17.9 8.3L18.7 10.4L21.3 10.5L21.3 13.5L18.7 13.6L17.9 15.7L19.6 17.5L17.5 19.6L15.7 17.9L13.6 18.7L13.5 21.3L10.5 21.3L10.4 18.7L8.3 17.9L6.5 19.6L4.4 17.5L6.1 15.7L5.3 13.6L2.7 13.5L2.7 10.5L5.3 10.4L6.1 8.3L4.4 6.5L6.5 4.4L8.3 6.1z" /></>,
  previous: <path d="M18.5 6v12L9 12zM6 6v12" />,
  next: <path d="M5.5 6v12L15 12zM18 6v12" />,
  pause: <path d="M7 5.5h2.5v13H7zM14.5 5.5H17v13h-2.5z" />,
  play: <path d="M7.5 5v14L19 12z" />,
  minus: <path d="M5 12h14" />,
  plus: <path d="M5 12h14M12 5v14" />,
  speaker: <path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5zM15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.8 7.8 0 0 1 0 11" />,
  mic: <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3" /></>,
  edit: <path d="M4 20l1-4.5L16.5 4l3.5 3.5L8.5 19z" />,
  lock: <><rect x="5" y="10.5" width="14" height="10" rx="2.5" /><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" /></>,
  check: <path d="M4.5 12.5l5 5L19.5 7" />,
  up: <path d="M6 14.5l6-6 6 6" />,
  down: <path d="M6 9.5l6 6 6-6" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  back: <path d="M9 5h10.5v14H9L3 12zM12 9.5l5 5M17 9.5l-5 5" />,
  search: <><circle cx="10.5" cy="10.5" r="6" /><path d="M15 15l5 5" /></>,
} satisfies Record<string, ReactNode>;

const ALL: Record<string, ReactNode> = { ...GLYPHS, ...CONTROLS };

interface Props {
  name: IconName | keyof typeof CONTROLS;
  size?: number;
  /** Strike-through line of the mute toggles; CSS shows it when pressed. */
  slash?: boolean;
}

export function Icon({ name, size = 28, slash }: Props) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      {ALL[name]}
      {slash && <path className="slash" d="M4 3.5l16 17" />}
    </svg>
  );
}

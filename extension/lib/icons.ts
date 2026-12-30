/**
 * 선 아이콘 (24×24, currentColor)
 * - 고정 문자열이라 innerHTML로 넣음. 서버 응답·페이지 글은 여기에 넣지 않음
 */
import type { Risk } from './api';

const svg = (body: string) =>
  `<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;

export const ICONS = {
  shield: svg('<path d="M12 3 4.5 6v5.5c0 4.6 3.2 8.4 7.5 9.5 4.3-1.1 7.5-4.9 7.5-9.5V6L12 3Z"/>'),
  alert: svg('<path d="M12 3 2.5 19.5h19L12 3Z"/><path d="M12 10v4.5"/><path d="M12 17.5h.01"/>'),
  caution: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5"/><path d="M12 16.5h.01"/>'),
  ok: svg('<circle cx="12" cy="12" r="9"/><path d="m8 12.5 2.8 2.8L16.5 9.5"/>'),
  close: svg('<path d="M6 6l12 12M18 6 6 18"/>'),
  text: svg('<path d="M4 5h16v11H9l-5 4V5Z"/><path d="M8 9h8M8 12.5h5"/>'),
  image: svg('<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m4.5 18 5-4.5 3 2.5 3.5-3.5 4 4"/>'),
  clock: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.3 2"/>'),
  file: svg('<path d="M6 3h8l5 5v13H6V3Z"/><path d="M14 3v5h5"/>'),
  mic: svg('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>'),
  link: svg('<path d="M10 14a4 4 0 0 0 5.7 0l3.1-3.1a4 4 0 0 0-5.7-5.7L12 6.3"/><path d="M14 10a4 4 0 0 0-5.7 0l-3.1 3.1a4 4 0 0 0 5.7 5.7L12 17.7"/>'),
  globe: svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>'),
  cart: svg('<path d="M3 4h2.5l2 11h10l2-8H6.3"/><circle cx="9" cy="19" r="1.4"/><circle cx="16.5" cy="19" r="1.4"/>'),
} as const;

export const RISK_ICON: Record<Risk, string> = { high: ICONS.alert, caution: ICONS.caution, low: ICONS.ok };

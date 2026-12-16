/**
 * 작은 선 아이콘 (24×24, currentColor). 코드에 박힌 고정 문자열이라 innerHTML로 넣어도 된다.
 * 서버 응답이나 페이지 글은 절대 여기에 넣지 않는다.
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
  external: svg('<path d="M14 4h6v6"/><path d="M20 4 11 13"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>'),
} as const;

export const RISK_ICON: Record<Risk, string> = { high: ICONS.alert, caution: ICONS.caution, low: ICONS.ok };

/**
 * 선 아이콘 (24×24, currentColor)
 * - 고정 문자열이라 innerHTML로 넣음. 서버 응답·페이지 글은 여기에 넣지 않음
 */
import type { Tone } from '../text/copy';

const svg = (body: string) =>
  `<svg viewBox="0 0 24 24" width="1em" height="1em" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;

const SHIELD = 'M12 1.8 21 5v6.6c0 5.6-3.7 9.4-9 11-5.3-1.6-9-5.4-9-11V5Z';
/** 안에 표시를 넣은 방패. fill: 속까지 칠함 */
const shield = (mark: string, fill = false) => svg(`<path d="${SHIELD}"${fill ? ' fill="currentColor"' : ''}/>${mark}`);

export const ICONS = {
  /** 로고이자 평소 상태: 반쪽을 칠한 방패. 안전하다는 뜻으로 읽히는 체크는 넣지 않음 */
  logo: `<svg viewBox="0 0 24 24" width="1em" height="1em" aria-hidden="true" focusable="false"><path d="${SHIELD}" fill="var(--ss-surface)"/><path d="M12 1.8 21 5v6.6c0 5.6-3.7 9.4-9 11Z" fill="var(--ss-brand-half)"/><path d="${SHIELD}" fill="none" stroke="var(--ss-brand)" stroke-width="1.8" stroke-linejoin="round"/></svg>`,
  danger: shield('<path d="M12 7v5.8M12 16.6h.01" stroke="var(--tone-fill)" stroke-width="2.6"/>', true),
  careful: shield('<path d="M12 7v5.8M12 16.6h.01" stroke-width="2.4"/>'),
  official: shield('<path d="m8 12 3 3 5.2-6"/>'),
  unsure: shield('<path d="M9.5 9.3c.2-3.4 5.4-3.2 5.1.2-.2 2-2.5 2-2.6 3.9M12 17h.01"/>'),
  shield: svg('<path d="M12 3 4.5 6v5.5c0 4.6 3.2 8.4 7.5 9.5 4.3-1.1 7.5-4.9 7.5-9.5V6L12 3Z"/>'),
  caution: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5"/><path d="M12 16.5h.01"/>'),
  close: svg('<path d="M6 6l12 12M18 6 6 18"/>'),
  text: svg('<path d="M4 5h16v11H9l-5 4V5Z"/><path d="M8 9h8M8 12.5h5"/>'),
  image: svg('<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="m4.5 18 5-4.5 3 2.5 3.5-3.5 4 4"/>'),
  clock: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5.2l3.3 2"/>'),
  file: svg('<path d="M6 3h8l5 5v13H6V3Z"/><path d="M14 3v5h5"/>'),
  mic: svg('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>'),
  globe: svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>'),
  cart: svg('<path d="M3 4h2.5l2 11h10l2-8H6.3"/><circle cx="9" cy="19" r="1.4"/><circle cx="16.5" cy="19" r="1.4"/>'),
} as const;

export const TONE_ICON: Record<Tone, string> = {
  high: ICONS.danger,
  caution: ICONS.careful,
  low: ICONS.logo,
  official: ICONS.official,
  none: ICONS.unsure,
};

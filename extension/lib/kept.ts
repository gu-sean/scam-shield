/**
 * 팝업에서 쓰던 글과 마지막 결과. 팝업은 바깥을 누르면 닫히므로 다시 열었을 때 이어서 보여 줌
 * - 디스크에 쓰지 않는 저장소(session)에만 두고, 10분 동안 쓰지 않으면 지움
 */
import { browser } from 'wxt/browser';
import type { LinkOutcome } from './site/link';
import type { TextCheckOutcome } from './messages';

export const KEEP_MINUTES = 10;
export const FORGET_ALARM = 'scam-shield-forget-check';

export interface Kept {
  at: number;
  text: string;
  /** 팝업을 열면 바로 검사함: 우클릭에서 넘어온 글, 검사 도중에 닫힌 글 */
  run?: boolean;
  outcome?: TextCheckOutcome | null;
  /** 링크만 붙여넣었을 때의 결과 */
  link?: LinkOutcome | null;
}

export async function keepCheck(kept: Omit<Kept, 'at'>): Promise<void> {
  if (!kept.text.trim()) return forgetCheck();
  await browser.storage.session.set({ keptCheck: { ...kept, at: Date.now() } satisfies Kept });
  await browser.alarms.create(FORGET_ALARM, { delayInMinutes: KEEP_MINUTES });
}

export async function getKeptCheck(): Promise<Kept | null> {
  const { keptCheck } = await browser.storage.session.get('keptCheck');
  const kept = keptCheck as Kept | undefined;
  return kept && Date.now() - kept.at < KEEP_MINUTES * 60_000 ? kept : null;
}

export async function forgetCheck(): Promise<void> {
  await browser.storage.session.remove('keptCheck');
}

/**
 * 검사 기록: 최근 50건을 이 브라우저의 로컬 저장소에만 둔다. 서버로 보내지 않는다.
 * 텍스트는 마스킹한 본문 앞부분만, URL은 호스트만 남긴다 (경로·쿼리에 개인 정보가 들어갈 수 있음).
 */
import { browser } from 'wxt/browser';

export const HISTORY_MAX = 50;
const PREVIEW_CHARS = 60;

export interface HistoryEntry {
  at: number;
  kind: 'text' | 'url' | 'file';
  risk: 'low' | 'caution' | 'high';
  score: number;
  /** 텍스트: 마스킹한 본문 앞부분, URL: 호스트, 파일: 번호를 가린 이름 */
  label: string;
}

export function preview(masked: string): string {
  const one = masked.replace(/\s+/g, ' ').trim();
  return one.length > PREVIEW_CHARS ? `${one.slice(0, PREVIEW_CHARS)}…` : one;
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return '';
  }
}

/** 새 기록을 맨 앞에 넣고 최대 개수를 넘는 오래된 기록은 버린다 */
export function addEntry(list: HistoryEntry[], entry: HistoryEntry, max = HISTORY_MAX): HistoryEntry[] {
  return [entry, ...list].slice(0, max);
}

export async function getHistory(): Promise<HistoryEntry[]> {
  const { history } = await browser.storage.local.get('history');
  return Array.isArray(history) ? (history as HistoryEntry[]) : [];
}

export async function recordHistory(entry: HistoryEntry): Promise<void> {
  await browser.storage.local.set({ history: addEntry(await getHistory(), entry) });
}

export async function clearHistory(): Promise<void> {
  await browser.storage.local.remove('history');
}

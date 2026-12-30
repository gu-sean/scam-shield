/**
 * 검사 기록: 최근 50건을 이 브라우저의 로컬 저장소에만 둠. 서버로 보내지 않음
 * 텍스트는 마스킹한 본문 앞부분만, URL은 호스트만 남김 (경로·쿼리에 개인 정보가 들어갈 수 있음)
 */
import { browser } from 'wxt/browser';
import { wholeChars } from './text/mask';
import type { Situation } from './text/help';

export const HISTORY_MAX = 50;
const PREVIEW_CHARS = 60;

export interface HistoryEntry {
  at: number;
  /** url: 들어간 사이트, link: 들어가지 않고 검사한 링크 */
  kind: 'text' | 'url' | 'link' | 'file';
  risk: 'low' | 'caution' | 'high';
  score: number;
  /** 텍스트: 마스킹한 본문 앞부분, URL·링크: 호스트, 파일: 번호를 가린 이름 */
  label: string;
  /** 판단하지 못한 글(lib/text/copy.ts isUnchecked)이나 어디로 가는지 모르는 단축 주소 */
  unchecked?: boolean;
  /** 판단한 이유. 검사한 글이 아니라 규칙의 설명 문구 (이 항목이 생기기 전 기록에는 없음) */
  reasons?: string[];
  /** 결과 창의 제목. 링크는 "네이버 공식 주소입니다"처럼 따로 정한 말을 씀 */
  title?: string;
  /** 결과 창의 요약 문장 */
  summary?: string;
  /** 할 일. 다시 열어 보는 사람에게 가장 필요한 것임 */
  actions?: string[];
  /** 위험한 글일 때 맞는 피해 안내 */
  help?: Situation;
  /** 같은 결과가 되풀이된 횟수. 없으면 한 번 */
  times?: number;
}

/** 카카오톡에서 복사하면 줄마다 붙는 이름표와 날짜 줄: "[김민수] [오후 3:12] ", "2026년 12월 8일 오후 3:12, 김민수 : " */
const CHAT_HEAD =
  /^[ \t]*(\[[^\]\n]{1,30}\] \[(오전|오후) ?\d{1,2}:\d{2}\] ?|\d{4}(년|\.) ?\d{1,2}(월|\.) ?\d{1,2}(일|\.)? (오전|오후) ?\d{1,2}:\d{2}, [^:\n]{1,30} : ?|-{3,}[^\n]*-{3,}[ \t]*$)/gm;

/** 검사한 글의 제목. 이름표가 앞을 차지하면 무슨 글인지 알 수 없고, 기록에 남의 이름이 남음 */
export function titleOf(text: string): string {
  return text.replace(CHAT_HEAD, '').replace(/\s+/g, ' ').trim() || text.trim();
}

export function preview(masked: string): string {
  const one = titleOf(masked).replace(/\s+/g, ' ').trim();
  return one.length > PREVIEW_CHARS ? `${wholeChars(one.slice(0, PREVIEW_CHARS))}…` : one;
}

/** 긴 파일 이름은 가운데를 줄임. 악성 파일은 이름을 길게 지어 끝의 확장자(.pdf.apk)를 숨김 */
export function shortName(name: string, max: number): string {
  const chars = [...name.replace(/\s+/g, ' ').trim()];
  if (chars.length <= max) return chars.join('');
  const tail = Math.ceil(max / 2);
  return `${chars.slice(0, max - tail - 1).join('')}…${chars.slice(-tail).join('')}`;
}

export function hostOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return '';
  }
}

const same = (a: HistoryEntry, b: HistoryEntry) =>
  a.kind === b.kind && a.label === b.label && a.risk === b.risk && Boolean(a.unchecked) === Boolean(b.unchecked);

/**
 * 새 기록을 맨 앞에 넣고 최대 개수를 넘는 오래된 기록은 버림
 * 같은 결과는 한 줄로 묶음: 위험한 사이트 하나를 여러 번 열면 다른 기록이 모두 밀려남
 */
export function addEntry(list: HistoryEntry[], entry: HistoryEntry, max = HISTORY_MAX): HistoryEntry[] {
  const before = list.filter((h) => same(h, entry));
  const times = before.reduce((n, h) => n + (h.times ?? 1), 1);
  return [times > 1 ? { ...entry, times } : entry, ...list.filter((h) => !same(h, entry))].slice(0, max);
}

export async function getHistory(): Promise<HistoryEntry[]> {
  const { history } = await browser.storage.local.get('history');
  return Array.isArray(history) ? (history as HistoryEntry[]) : [];
}

let last: Promise<void> = Promise.resolve();

/** 한 번에 하나씩 씀. 사진 속 글과 QR처럼 동시에 끝난 검사가 서로의 기록을 덮어쓰지 않게 */
function change(next: (list: HistoryEntry[]) => HistoryEntry[]): Promise<void> {
  last = last
    .catch(() => undefined)
    .then(async () => browser.storage.local.set({ history: next(await getHistory()) }));
  return last;
}

export const recordHistory = (entry: HistoryEntry): Promise<void> => change((list) => addEntry(list, entry));

export const removeHistory = (entry: HistoryEntry): Promise<void> =>
  change((list) => list.filter((h) => h.at !== entry.at || !same(h, entry)));

export async function clearHistory(): Promise<void> {
  await browser.storage.local.remove('history');
}

/** 지운 기록을 원래 있던 자리(시간순)로 되돌림. 그사이 새로 쌓인 기록은 남김 */
export const restoreHistory = (removed: HistoryEntry[]): Promise<void> =>
  change((list) => [...list, ...removed].sort((a, b) => b.at - a.at).slice(0, HISTORY_MAX));

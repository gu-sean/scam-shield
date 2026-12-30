import { describe, expect, it, vi } from 'vitest';
import { addEntry, type HistoryEntry, hostOf, preview, recordHistory, removeHistory, restoreHistory, shortName, titleOf } from './history';

// 읽기와 쓰기에 시간이 걸리는 저장소
const store = vi.hoisted((): Record<string, unknown> => ({}));
vi.mock('wxt/browser', () => {
  const later = () => new Promise((r) => setTimeout(r, 1));
  const local = {
    get: async () => (await later(), { ...store }),
    set: async (v: object) => (await later(), void Object.assign(store, v)),
  };
  return { browser: { storage: { local } } };
});

const entry = (n: number): HistoryEntry => ({ at: n, kind: 'text', risk: 'low', score: 0, label: `#${n}` });

describe('검사 기록', () => {
  it('최근 것이 앞에 오고 50건을 넘지 않는다', () => {
    let list: HistoryEntry[] = [];
    for (let i = 1; i <= 60; i++) list = addEntry(list, entry(i));
    expect(list).toHaveLength(50);
    expect(list[0]?.at).toBe(60);
    expect(list.at(-1)?.at).toBe(11);
  });
  it('같은 결과는 맨 앞 한 줄로 묶고 횟수를 센다', () => {
    const visit = (at: number, more: Partial<HistoryEntry> = {}): HistoryEntry => ({ at, kind: 'url', risk: 'high', score: 80, label: 'a.top', ...more });
    let list = [entry(1)];
    for (const at of [2, 3, 4]) list = addEntry(list, visit(at));
    expect(list.map((h) => [h.label, h.at, h.times])).toEqual([['a.top', 4, 3], ['#1', 1, undefined]]);
  });
  it('판정이나 종류가 다르면 묶지 않는다', () => {
    const visit = (more: Partial<HistoryEntry>): HistoryEntry => ({ at: 1, kind: 'url', risk: 'low', score: 0, label: 'a.top', ...more });
    let list: HistoryEntry[] = [];
    for (const more of [{}, { risk: 'high' as const }, { kind: 'link' as const }, { kind: 'link' as const, unchecked: true }]) list = addEntry(list, visit(more));
    expect(list).toHaveLength(4);
  });
  it('URL은 호스트만 남긴다', () => {
    expect(hostOf('https://naevr-login.com/a/b?token=secret#x')).toBe('naevr-login.com');
    expect(hostOf('not a url')).toBe('');
  });
  it('본문은 한 줄로 줄여 앞부분만 남긴다', () => {
    expect(preview('엄마\n나   폰')).toBe('엄마 나 폰');
    expect(preview('가'.repeat(100))).toBe(`${'가'.repeat(60)}…`);
  });
  it('카카오톡에서 복사한 이름표와 날짜 줄은 제목에서 뺀다', () => {
    expect(titleOf('[김민수] [오후 3:12] 엄마 나 폰 고장나서\n[김민수] [오후 3:13] 이 계좌로 보내줘')).toBe('엄마 나 폰 고장나서 이 계좌로 보내줘');
    expect(titleOf('--------------- 2026년 12월 8일 화요일 ---------------\n[딸] [오전 9:01] 엄마')).toBe('엄마');
    expect(titleOf('2026년 12월 8일 오후 2:11, 딸 : 엄마 나 폰 고장')).toBe('엄마 나 폰 고장');
    expect(titleOf('[CJ대한통운] 배송 보류')).toBe('[CJ대한통운] 배송 보류');
    expect(titleOf('[김민수] [오후 3:12] ')).toBe('[김민수] [오후 3:12]');
  });
});

it('긴 파일 이름은 끝의 확장자가 보이게 줄인다', () => {
  expect(shortName('회의록.txt', 26)).toBe('회의록.txt');
  const short = shortName('아주 긴 이름의 청첩장 모바일 초대장 최종본 2026.pdf.apk', 26);
  expect([...short]).toHaveLength(26);
  expect(short.endsWith('2026.pdf.apk')).toBe(true);
});

it('동시에 끝난 검사도 모두 기록한다', async () => {
  await Promise.all([recordHistory(entry(1)), recordHistory(entry(2))]);
  expect((store.history as HistoryEntry[]).map((h) => h.label)).toEqual(['#2', '#1']);
});

it('하나만 지우고, 되돌리면 시간순 제자리로 돌아온다', async () => {
  store.history = [entry(3), entry(2), entry(1)];
  await removeHistory(entry(2));
  expect((store.history as HistoryEntry[]).map((h) => h.at)).toEqual([3, 1]);
  await recordHistory(entry(4)); // 그사이 새로 검사한 것
  await restoreHistory([entry(2)]);
  expect((store.history as HistoryEntry[]).map((h) => h.at)).toEqual([4, 3, 2, 1]);
});

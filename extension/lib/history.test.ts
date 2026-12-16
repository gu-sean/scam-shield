import { describe, expect, it } from 'vitest';
import { addEntry, type HistoryEntry, hostOf, preview } from './history';

const entry = (n: number): HistoryEntry => ({ at: n, kind: 'text', risk: 'low', score: 0, label: `#${n}` });

describe('검사 기록', () => {
  it('최근 것이 앞에 오고 50건을 넘지 않는다', () => {
    let list: HistoryEntry[] = [];
    for (let i = 1; i <= 60; i++) list = addEntry(list, entry(i));
    expect(list).toHaveLength(50);
    expect(list[0]?.at).toBe(60);
    expect(list.at(-1)?.at).toBe(11);
  });
  it('URL은 호스트만 남긴다', () => {
    expect(hostOf('https://naevr-login.com/a/b?token=secret#x')).toBe('naevr-login.com');
    expect(hostOf('not a url')).toBe('');
  });
  it('본문은 한 줄로 줄여 앞부분만 남긴다', () => {
    expect(preview('엄마\n나   폰')).toBe('엄마 나 폰');
    expect(preview('가'.repeat(100))).toBe(`${'가'.repeat(60)}…`);
  });
});

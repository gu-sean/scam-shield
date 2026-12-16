import { describe, expect, it } from 'vitest';
import { actionsHeading, timeAgo } from './copy';

describe('timeAgo', () => {
  const now = new Date('2026-12-17T12:00:00+09:00').getTime();
  it('1분 안은 방금, 1시간 안은 분, 하루 안은 시간', () => {
    expect(timeAgo(now - 20_000, now)).toBe('방금');
    expect(timeAgo(now - 5 * 60_000, now)).toBe('5분 전');
    expect(timeAgo(now - 3 * 3_600_000, now)).toBe('3시간 전');
  });
  it('하루가 넘으면 날짜', () => {
    expect(timeAgo(now - 3 * 86_400_000, now)).toMatch(/12월\s*14일/);
  });
});

describe('actionsHeading', () => {
  it('특이사항 없음이면 "그래도 의심되면"', () => {
    expect(actionsHeading('low')).toBe('그래도 의심되면');
    expect(actionsHeading('high')).toBe('이렇게 하세요');
  });
});

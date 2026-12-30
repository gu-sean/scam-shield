import { describe, expect, it } from 'vitest';
import { actionsHeading, isUnchecked, notChecked, reportStatus, resultText, timeAgo } from './copy';

describe('검사하지 못했을 때', () => {
  it('오류 다음 줄에 그동안 하지 말아야 할 일을 붙인다', () => {
    expect(notChecked('연결하지 못했습니다.', 'text')).toBe('연결하지 못했습니다.\n결과를 볼 때까지 돈을 보내거나 링크를 누르지 마세요.');
    expect(notChecked('연결하지 못했습니다.', 'file')).toContain('파일을 열지 마세요');
  });
});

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

describe('reportStatus', () => {
  it('신고 응답을 버튼 문구로 바꾼다', () => {
    expect(reportStatus({ ok: true, data: true })).toContain('신고했습니다');
    expect(reportStatus({ ok: true, data: false })).toContain('이미');
    expect(reportStatus({ ok: false, error: '요청이 너무 많습니다' })).toBe('요청이 너무 많습니다');
    expect(reportStatus(undefined)).toContain('보내지 못했');
  });
});

describe('판단하지 못한 글', () => {
  const old = '돈·정보 요구나 낯선 링크가 있어 정밀 판정이 필요했지만 하지 못했습니다. 상대방이 누구인지 다른 경로로 확인하세요';
  it('서버가 알려 주면 그대로, 옛 서버는 문구로 안다', () => {
    expect(isUnchecked({ risk: 'low', summary: '', unchecked: true })).toBe(true);
    expect(isUnchecked({ risk: 'low', summary: old })).toBe(true);
    expect(isUnchecked({ risk: 'low', summary: '뚜렷하게 일치하는 부분을 찾지 못했습니다' })).toBe(false);
    expect(isUnchecked({ risk: 'caution', summary: old })).toBe(false);
  });
  it("복사한 글도 '특이사항 없음'이나 0점이라고 하지 않는다", () => {
    const text = resultText({ risk: 'low', score: 0, summary: old, actions: ['직접 확인하세요'] });
    expect(text).toContain('확인이 필요합니다');
    expect(text).toContain('이렇게 하세요');
    expect(text).not.toMatch(/특이사항 없음|0\/100/);
  });
});

it('경고하지 않은 결과에는 점수를, 하나뿐인 할 일에는 번호를 붙이지 않는다', () => {
  const text = resultText({ risk: 'low', score: 10, summary: '', actions: ['직접 확인하세요'] });
  expect(text).toContain('특이사항 없음\n');
  expect(text).not.toMatch(/\/100|1\. /);
});

it('복사하는 글: 판정, 까닭, 할 일, 주의 문구', () => {
  const text = resultText({ risk: 'high', score: 80, summary: '가족 사칭과 비슷합니다', actions: ['직접 전화하세요', '112에 알리세요'] });
  expect(text).toContain('위험도 높음 (80/100)\n가족 사칭과 비슷합니다');
  expect(text).toContain('2. 112에 알리세요');
  expect(text).toContain('틀리거나 놓칠 수');
});

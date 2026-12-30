import { describe, expect, it } from 'vitest';
import { actionsHeading, glue, isUnchecked, notChecked, reportStatus, resultText, splitAction, timeAgo } from './copy';

describe('검사하지 못했을 때', () => {
  it('오류 다음 줄에 그동안 하지 말아야 할 일을 붙인다', () => {
    expect(notChecked('연결하지 못했습니다.', 'text')).toBe('연결하지 못했습니다.\n결과를 볼 때까지 돈을 보내거나 링크를 누르지 마세요.\n급하면 1394(피싱 통합신고)에 물어보세요.');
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

describe('glue', () => {
  it('괄호와 조사, 한 글자 낱말과 다음 말을 붙이고 보이는 글자는 그대로 둔다', () => {
    const text = '공식 주소(naver.com)가 아닙니다. 이 글만으로는 알 수 없습니다';
    expect(glue(text)).toBe('공식 주소(naver.com)\u2060가 아닙니다. 이\u00a0글만으로는 알\u00a0수\u00a0없습니다');
    expect(glue(text).replace(/\u2060/g, '').replace(/\u00a0/g, ' ')).toBe(text);
    expect(glue('돈이 급하다고 하면')).toBe('돈이 급하다고 하면');
  });
});

describe('splitAction', () => {
  it('할 행동을 앞에, 까닭을 뒤에 둔다', () => {
    expect(splitAction('수수료를 먼저 받는 곳은 없습니다. 돈을 보내지 마세요')).toEqual({ lead: '돈을 보내지 마세요', rest: '수수료를 먼저 받는 곳은 없습니다.' });
    expect(splitAction('돈을 보내지 마세요. 그런 곳은 사기입니다')).toEqual({ lead: '돈을 보내지 마세요', rest: '그런 곳은 사기입니다' });
  });

  it('한 문장이면 그대로 두고, 주소의 점에서는 나누지 않는다', () => {
    const one = '경찰청(ecrm.police.go.kr)이나 112에 신고하세요';
    expect(splitAction(one)).toEqual({ lead: one, rest: '' });
    expect(splitAction('기관은 전화로 이체를 요구하지 않습니다')).toEqual({ lead: '기관은 전화로 이체를 요구하지 않습니다', rest: '' });
  });
});

describe('actionsHeading', () => {
  it('의심할 점이 없으면 "그래도 의심되면"', () => {
    expect(actionsHeading('low')).toBe('그래도 의심되면');
    expect(actionsHeading('high')).toBe('지금 이렇게 하세요');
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
  it("복사한 글도 '의심할 점을 못 찾았습니다'나 0점이라고 하지 않는다", () => {
    const text = resultText({ risk: 'low', score: 0, summary: old, actions: ['직접 확인하세요'] });
    expect(text).toContain('확인이 필요합니다');
    expect(text).toContain('이렇게 하세요');
    expect(text).not.toMatch(/못 찾았습니다|0\/100/);
  });
});

it('경고하지 않은 결과에는 점수를, 하나뿐인 할 일에는 번호를 붙이지 않는다', () => {
  const text = resultText({ risk: 'low', score: 10, summary: '', actions: ['직접 확인하세요'] });
  expect(text).toContain('의심할 점을 못 찾았습니다\n');
  expect(text).not.toMatch(/\/100|1\. /);
});

it('복사하는 글: 판정, 까닭, 할 일, 주의 문구', () => {
  const text = resultText({ risk: 'high', score: 80, summary: '가족 사칭과 비슷합니다', actions: ['직접 전화하세요', '112에 알리세요'] });
  expect(text).toContain('사기가 의심됩니다 (위험 점수 80/100)\n가족 사칭과 비슷합니다');
  expect(text).toContain('2. 112에 알리세요');
  expect(text).toContain('틀리거나 놓칠 수');
});

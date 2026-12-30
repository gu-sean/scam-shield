import { describe, expect, it } from 'vitest';
import { HELP, helpFor, isSituation, SITUATIONS } from './help';

const steps = SITUATIONS.flatMap((s) => HELP[s].steps);

it('링크는 확인한 공식 기관만 https로 연다', () => {
  const hosts = new Set(steps.flatMap((s) => s.links ?? []).map((l) => new URL(l.url)).map((u) => `${u.protocol}//${u.host}`));
  expect([...hosts].sort()).toEqual([
    'https://d4u.stop.or.kr',
    'https://ecrm.police.go.kr',
    'https://pd.fss.or.kr',
    'https://www.msafer.or.kr',
    'https://www.payinfo.or.kr',
  ]);
});

it('전화번호는 공공기관 대표번호만 쓴다', () => {
  expect([...new Set(steps.flatMap((s) => s.calls ?? []).map((c) => c.number))].sort()).toEqual(['02-735-8994', '112', '118', '1332', '1394']);
});

it('주소 뒤의 상황 이름만 받는다', () => {
  expect(isSituation('trade')).toBe(true);
  expect(isSituation('')).toBe(false);
  expect(isSituation('<img>')).toBe(false);
});

describe('helpFor', () => {
  it('수법에 맞는 대처 화면을 고른다', () => {
    const pick = (scam_type: 'phishing' | 'impersonation' | 'secondhand' | null, summary = '', signals: string[] = []) =>
      helpFor({ scam_type, summary, signals });
    expect(pick('impersonation')).toBe('money');
    expect(pick(null)).toBe('money');
    expect(pick('secondhand')).toBe('trade');
    expect(pick('phishing')).toBe('info');
    expect(pick('phishing', '사진이나 영상을 퍼뜨리겠다고 협박해 돈을 요구하는 수법과 비슷합니다')).toBe('threat');
    expect(pick('impersonation', '가족을 해치겠다고 협박해 돈을 요구하는 수법과 비슷합니다')).toBe('money');
    expect(pick('secondhand', '투자 수익을 미끼로 돈을 보내게 하는 수법과 비슷합니다')).toBe('money');
    expect(pick('impersonation', '아는 사람인 척하며 인증번호를 받아 내 계정을 빼앗는 수법과 비슷합니다')).toBe('info');
    expect(pick('impersonation', '', ['앱 설치 유도'])).toBe('app');
    expect(pick('impersonation', '통장이나 카드를 넘겨받아 범죄에 쓰는 수법과 비슷합니다')).toBe('info');
  });
});

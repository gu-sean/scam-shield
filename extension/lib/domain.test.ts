import { describe, expect, it } from 'vitest';
import { DEFAULT_BRANDS } from './brands';
import { analyzeUrl, editDistance, extractHost, hostPrefix, punycodeDecode } from './domain';
import { hashIdentifiers, maskText } from './mask';

const codes = (url: string) => analyzeUrl(url, DEFAULT_BRANDS).map((s) => s.code);

describe('analyzeUrl (backend와 같은 결과여야 함)', () => {
  it.each([
    'https://www.naver.com',
    'https://nid.naver.com/login',
    'https://m.bunjang.co.kr/products/1',
    'https://github.com',
  ])('%s 는 신호 없음', (url) => expect(codes(url)).toEqual([]));

  it.each([
    ['https://naevr-login.com/auth', 'TYPOSQUAT'],
    ['http://kaka0.com', 'TYPOSQUAT'],
    ['https://kakao-pay-secure.com', 'BRAND_IN_DOMAIN'],
    ['https://bunjang-safepay.shop/pay', 'BRAND_IN_DOMAIN'],
    ['http://192.168.0.10/login', 'IP_HOST'],
    ['http://192.168.0.1.ip-verify.net/kb', 'IP_LIKE_HOST'],
    ['https://t0ss-pay.com', 'TYPOSQUAT'],
    ['https://netfiix-billing.com', 'TYPOSQUAT'],
    ['https://nhis-check.cc', 'BRAND_IN_DOMAIN'],
    ['https://police-kr.online/report', 'GOV_LOOKALIKE'],
    ['https://nts-korea.top', 'GOV_LOOKALIKE'],
  ])('%s 는 %s', (url, code) => expect(codes(url)).toContain(code));

  it.each(['https://www.police.go.kr', 'https://met.police.uk', 'https://www.gov.uk', 'https://www.korea.net'])(
    '%s 는 진짜 정부 사이트라 신호 없음',
    (url) => expect(codes(url)).toEqual([]),
  );

  it.each(['https://boss-shop.com', 'https://moss.kr', 'https://this-site.com', 'https://www.hanjinkal.co.kr'])(
    '%s 는 짧은 키워드와 한 글자 차이여도 신호 없음',
    (url) => expect(codes(url)).toEqual([]),
  );

  it('www와 스킴을 정리한다', () => expect(extractHost('www.Naver.com/a')).toBe('naver.com'));
  it('글자 뒤바뀜은 거리 1', () => expect(editDistance('naevr', 'naver')).toBe(1));
});

describe('철자 변형을 보지 않는 브랜드 (fuzzy: false)', () => {
  it('흔한 낱말 도메인은 건드리지 않는다', () => {
    expect(codes('https://applied.com')).toEqual([]);
    expect(codes('https://cloud.com/login')).toEqual([]);
  });
  it('이름이 들어 있거나 숫자로 바꾼 경우는 잡는다', () => {
    expect(codes('https://appleid-verify.support')).toEqual(['BRAND_IN_DOMAIN']);
    expect(codes('https://icl0ud-login.com')).toEqual(['TYPOSQUAT']);
    expect(codes('https://www.apple.com')).toEqual([]);
  });
});

describe('maskText', () => {
  it('조사가 붙은 전화번호도 가린다', () => {
    const masked = maskText('010-1234-5678로 연락해, 메일은 hong@example.com');
    expect(masked).toContain('010-****-5678로');
    expect(masked).not.toContain('1234-5678');
    expect(masked).toContain('h***@example.com');
  });

  it('계좌번호와 주민번호를 가린다', () => {
    const masked = maskText('국민 123456-78-901234 주민 900101-1234567');
    expect(masked).not.toContain('901234');
    expect(masked).not.toContain('1234567');
  });

  it('형식이 달라도 같은 번호는 같은 해시', async () => {
    const [a] = await hashIdentifiers('010-1234-5678');
    const [b] = await hashIdentifiers('01012345678');
    expect(a).toBe(b);
    expect(a).toMatch(/^[0-9a-f]{64}$/);
  });
});

describe('hostPrefix', () => {
  it('서버 host_hash 앞 8자리와 같다 (backend/app/blocklist.py)', async () => {
    // 기대값은 백엔드에서 계산한 값: host_hash('free-gift-claim.example.net')[:8]
    expect(await hostPrefix('free-gift-claim.example.net', 8)).toBe('5560c5d5');
  });
});

describe('실제 사이트 오탐', () => {
  it('카드사·쿠팡이츠·우체국예금 같은 진짜 사이트에는 신호가 없다', () => {
    for (const host of [
      'epostbank.go.kr',
      'www.shinhancard.com',
      'www.bccard.com',
      'www.coupangeats.com',
      'shinhanlife.co.kr',
    ]) {
      expect(analyzeUrl(`https://${host}/`, DEFAULT_BRANDS), host).toEqual([]);
    }
  });
  it('같은 브랜드의 가짜 도메인은 여전히 잡는다', () => {
    for (const host of ['shinhancard-login.com', 'coupangeats-event.com', 'bccard-pay.com']) {
      expect(analyzeUrl(`https://${host}/`, DEFAULT_BRANDS).length, host).toBeGreaterThan(0);
    }
  });
});

describe('real Korean sites (backend/eval/real_sites.txt)', () => {
  it('get no local URL signal, same list as the server test', async () => {
    const { readFileSync } = await import('node:fs');
    const { fileURLToPath } = await import('node:url');
    const path = fileURLToPath(new URL('../../backend/eval/real_sites.txt', import.meta.url));
    const hosts = readFileSync(path, 'utf-8')
      .split('\n')
      .map((l) => l.trim())
      .filter((l) => l && !l.startsWith('#'));
    expect(hosts.length).toBeGreaterThanOrEqual(150);
    const flagged = hosts.filter((h) => codes(`https://${h}/`).length > 0);
    expect(flagged).toEqual([]);
  });
});

describe('domain before @', () => {
  it('flags a domain-looking userinfo, like the server', () => {
    expect(codes('https://www.naver.com@evil-login.top/x')).toEqual(['USERINFO_HOST']);
    expect(codes('http://naver.com%2F@evil.top')).toEqual(['USERINFO_HOST']);
  });
  it('leaves plain credentials and the real official host alone', () => {
    expect(codes('https://user:pw@naver.com')).toEqual([]);
    expect(codes('https://evil.top@naver.com')).toEqual([]);
    expect(codes('https://www.naver.com/a@b')).toEqual([]);
  });
});

describe('look-alike letters', () => {
  it('decodes punycode', () => {
    expect(punycodeDecode('80ak6aa92e')).toBe('аррӏе');
    expect(punycodeDecode('kkobank-2fgb')).toBe('kаkаobank');
  });
  it('flags Cyrillic look-alikes and Hangul brand names, like the server', () => {
    expect(codes('https://nаver.com/login')).toEqual(['HOMOGLYPH_HOST']);
    expect(codes('https://xn--kkobank-2fgb.com')).toEqual(['HOMOGLYPH_HOST']);
    expect(codes('https://네이버.com')).toEqual(['BRAND_IN_DOMAIN']);
  });
  it('leaves ordinary non-Latin domains alone', () => {
    expect(codes('https://münchen.de')).toEqual([]);
    expect(codes('https://한글도메인.kr')).toEqual([]);
  });
});

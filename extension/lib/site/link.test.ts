import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import { DEFAULT_BRANDS } from './brands';
import { analyzeUrl } from './domain';
import { linkCopyText, linksInText, linkText, localLinkResult, onlyLink } from './link';

const text = (url: string, risk: 'low' | 'caution' | 'high' = 'low') => linkText(url, risk, DEFAULT_BRANDS);

describe('링크 검사 문구', () => {
  it('위험하면 들어가지 말라고 한다', () => {
    expect(text('https://naver.com.login-check.top/', 'high').summary).toContain('들어가지 마세요');
    expect(text('https://naevr.com/', 'caution').tone).toBe('caution');
  });
  it('공식 주소', () => expect(text('https://www.naver.com/a').title).toBe('네이버 공식 주소입니다'));
  it('단축 주소는 공식 회사가 운영해도 안전하다고 하지 않는다', () => {
    expect(text('https://naver.me/xAbC').tone).toBe('none');
    expect(text('https://bit.ly/3x').title).toContain('알 수 없습니다');
  });
  it('위험한 단축 주소는 위험하다고 한다', () => expect(text('https://bit.ly/3x', 'high').tone).toBe('high'));
  it('나머지는 안전을 보장하지 않는다고 적는다', () => expect(text('https://example.org/').summary).toContain('보장하지는 않습니다'));
  it('단축 주소 목록이 서버와 같다', () => {
    const server = readFileSync('../backend/app/detection/domain.py', 'utf-8').split('PUBLIC_SHORTENERS = frozenset(')[1]!.split(')')[0]!;
    const hosts = [...server.matchAll(/"([^"]+)"/g)].map((m) => m[1]!);
    expect(hosts.length).toBeGreaterThan(10);
    for (const host of hosts) expect(text(`https://${host}/a`).tone, host).toBe('none');
  });
});

it('복사하는 글: 판정과 까닭은 있고, 눌리는 주소는 없다', () => {
  const url = 'https://naevr.com/a?t=1';
  const copied = linkCopyText({ url, text: text(url, 'caution'), result: localLinkResult(analyzeUrl(url, DEFAULT_BRANDS))! });
  expect(copied).toContain('이 링크를 조심하세요\n주소: naevr[.]com');
  expect(copied).toContain('철자가 비슷한');
  expect(copied).not.toContain('naevr.com');
});

describe('글 속 링크', () => {
  const found = (text: string) => linksInText(text, DEFAULT_BRANDS).map((l) => `${l.kind} ${l.host}`);
  it('흉내 낸 주소를 먼저, 까닭과 함께', () => {
    const links = linksInText('www.naver.com 말고 여기로 naver.com.login-check.top/a 확인', DEFAULT_BRANDS);
    expect(links.map((l) => l.kind)).toEqual(['fake', 'official']);
    expect(links[0]).toMatchObject({ host: 'naver.com.login-check.top', note: expect.stringContaining('네이버') });
  });
  it.each([
    ['택배 조회 https://bit.ly/3x, 문의 주세요', ['short bit.ly']],
    ['네이버 단축 naver.me/abc', ['short naver.me']],
    ['홈페이지(example.org)에서 보세요. example.org/b', ['unknown example.org']],
    ['naver.com에서 확인하세요', ['official naver.com']],
    ['메일 me@naver.com, 3.5만원, 오늘 3시.내일', []],
    ['이벤트 https://link.naver.com/bridge?url=https%3A%2F%2Fevil-shop.top%2Fa', ['unknown evil-shop.top', 'official link.naver.com']],
    ['조심 naevr[.]com 이래', ['fake naevr.com']],
    ['링크 없는 글입니다', []],
  ])('%j', (text, want) => expect(found(text)).toEqual(want));
  it('서버와 같은 최상위 도메인 목록을 쓴다', () => {
    const server = readFileSync('../backend/app/detection/rules/base.py', 'utf-8').split('_TLDS = (')[1]!.split(')')[0]!;
    const tlds = [...server.matchAll(/"([^"]+)"/g)].map((m) => m[1]).join('').split('|');
    expect(tlds.length).toBeGreaterThan(40);
    for (const tld of tlds) expect(found(`여기 abcdef.${tld}/x 보세요`), tld).toHaveLength(1);
  });
});

describe('링크 하나만 붙여넣었는지', () => {
  it.each([
    [' https://bit.ly/3x \n', 'https://bit.ly/3x'],
    ['han.gl/abc', 'http://han.gl/abc'],
    ['https://a.kr/p?t=1#secret', 'https://a.kr/p?t=1'],
  ])('%j', (text, url) => expect(onlyLink(text)).toBe(url));
  it.each(['', '택배 확인 https://bit.ly/3x', 'https://a.kr https://b.kr', '010-1234-5678', 'me@naver.com', '3.5만원', '안녕하세요.'])(
    '글로 검사: %j',
    (text) => expect(onlyLink(text)).toBeNull(),
  );
});

describe('서버에 묻지 못한 링크', () => {
  it('규칙에 걸리면 주의', () => {
    const r = localLinkResult(analyzeUrl('https://naevr.com/', DEFAULT_BRANDS));
    expect(r?.risk).toBe('caution');
    expect(r?.official_url).toContain('naver.com');
  });
  it('걸린 것이 없으면 결과를 지어내지 않는다', () => expect(localLinkResult([])).toBeNull());
});

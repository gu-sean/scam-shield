import { describe, expect, it } from 'vitest';
import { DEFAULT_BRANDS } from './brands';
import type { Settings } from '../settings';
import type { Risk } from '../api';
import { afterReload, siteState } from './site';

const settings = { autoCheck: true, pageCheck: false, largeText: false, allowlist: ['shop.example.com'] } as Settings;
const kind = (url: string, risk: Risk | null = 'low', s = settings) =>
  siteState(url, risk, s, DEFAULT_BRANDS)?.kind;

describe('지금 사이트 상태', () => {
  it('확장 화면이나 크롬 화면은 보여 주지 않는다', () => {
    expect(kind('chrome://extensions')).toBeUndefined();
    expect(kind('file:///C:/a.html')).toBeUndefined();
    expect(kind('https://chromewebstore.google.com/detail/a', null)).toBeUndefined();
    expect(kind('https://chromewebstore.google.com.evil.top/', null)).toBe('unchecked');
  });
  it('공식 사이트, 믿기로 한 사이트, 경고한 사이트를 구별한다', () => {
    expect(kind('https://nid.naver.com/login')).toBe('official');
    expect(kind('https://shop.example.com/a')).toBe('trusted');
    expect(kind('https://naevr-login.com', 'high')).toBe('high');
    expect(kind('https://naevr-login.com', 'caution')).toBe('caution');
  });
  it('새로고침해도 안 되면 새로고침하라고 되풀이하지 않는다', () => {
    const still = afterReload(siteState('https://example.org', null, settings, DEFAULT_BRANDS));
    expect(still?.note).toContain('붙여넣으세요');
    const clear = siteState('https://example.org', 'low', settings, DEFAULT_BRANDS);
    expect(afterReload(clear)).toBe(clear);
  });
  it('검사하지 않은 것을 안전하다고 하지 않는다', () => {
    expect(kind('https://example.org', null, { ...settings, autoCheck: false })).toBe('off');
    expect(kind('https://example.org', null)).toBe('unchecked');
    expect(kind('https://example.org')).toBe('clear');
    expect(siteState('https://example.org', 'low', settings, DEFAULT_BRANDS)?.note).toContain('보장하지');
  });
});

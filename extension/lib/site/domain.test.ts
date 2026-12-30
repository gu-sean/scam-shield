import { describe, expect, it } from 'vitest';
import { DEFAULT_BRANDS } from './brands';
import { analyzeUrl, editDistance, extractHost, hostPrefix, punycodeDecode, shownHost, splitHost } from './domain';
import { hashIdentifiers, maskText } from '../text/mask';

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
    ['https://minwon24.top', 'GOV_LOOKALIKE'],
    ['https://woori-bank.top', 'BRAND_IN_DOMAIN'],
    ['https://cj-logistics.top/a', 'BRAND_IN_DOMAIN'],
    ['https://e-fine24.cyou', 'LURE_HOST'],
    ['https://bugo-info.top/3', 'LURE_HOST'],
    ['https://npay-order.shop/8812', 'LURE_HOST'],
    ['https://ibk-bank.co', 'BRAND_IN_DOMAIN'],
    ['https://kisa-or-kr.com', 'LURE_HOST'],
    ['https://paypal.com.account-check.net', 'LURE_HOST'],
    ['https://amazon.co.jp.order-update.top', 'LURE_HOST'],
    ['https://office365-verify.com', 'LURE_HOST'],
    ['https://kt-usim.top', 'LURE_HOST'],
    ['https://yanolja-refund.com', 'LURE_HOST'],
    ['https://spotify-renewal.com', 'LURE_HOST'],
    ['https://dhl-korea.top', 'LURE_HOST'],
    ['https://kepco-pay.com', 'LURE_HOST'],
    ['https://fss-or.kr', 'LURE_HOST'],
    ['https://google-account-verify.com', 'LURE_HOST'],
    ['https://netfIix.com-billing.info', 'LURE_HOST'],
    ['https://telegram-kr.com/login', 'LURE_HOST'],
  ])('%s 는 %s', (url, code) => expect(codes(url)).toContain(code));

  it.each(['https://www.com-tech.co.kr', 'https://telegram.org', 'https://cloud.google.com', 'https://www.ibk.co.kr', 'https://steam-games.net', 'https://steam-games.online', 'https://color-kr.com', 'https://kr-asia.com'])('%s 는 신호 없음', (url) => expect(codes(url)).toEqual([]));

  it.each(['https://www.police.go.kr', 'https://met.police.uk', 'https://www.gov.uk', 'https://www.korea.net'])(
    '%s 는 진짜 정부 사이트라 신호 없음',
    (url) => expect(codes(url)).toEqual([]),
  );

  it.each(['https://boss-shop.com', 'https://moss.kr', 'https://this-site.com', 'https://www.hanjinkal.co.kr'])(
    '%s 는 짧은 키워드와 한 글자 차이여도 신호 없음',
    (url) => expect(codes(url)).toEqual([]),
  );

  it.each(['bugo.co.kr', 'safepay.com', 'one-post.com', 'up-bitcoin.com', 'define.xyz', 'kim-wedding.site', 'pay-help.shop'])(
    '%s 는 비슷한 이름의 평범한 주소라 신호 없음',
    (host) => expect(codes(`https://${host}/`)).toEqual([]),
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
  it('서버 host_hash 앞 8자리와 같다 (backend/app/stores/blocklist.py)', async () => {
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
    const path = fileURLToPath(new URL('../../../backend/eval/real_sites.txt', import.meta.url));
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

describe('가장 가까운 공식 도메인 (backend/tests/test_domain.py와 같은 목록)', () => {
  it.each([
    ['https://xn--kkobank-2fgb.com', 'kakaobank.com'],
    ['https://kakao-bank.top', 'kakaobank.com'],
    ['https://kakaobank-login.com', 'kakaobank.com'],
    ['https://kakaobanklogin.com', 'kakaobank.com'],
    ['https://kakaobamk.com', 'kakaobank.com'],
    ['https://카카오뱅크.com', 'kakaobank.com'],
    ['https://kakao-pay-secure.com', 'kakaopay.com'],
    ['https://kakaopaysecure.com', 'kakaopay.com'],
    ['https://kakaopaysec-event.top', 'kakaopaysec.com'],
    ['https://kakao-login.top', 'kakao.com'],
    ['http://kaka0.com', 'kakao.com'],
    ['https://toss-bank.top', 'tossbank.com'],
    ['https://t0ss-bank.com', 'tossbank.com'],
    ['https://shinhan-card.shop', 'shinhancard.com'],
    ['https://신한카드.com', 'shinhancard.com'],
    ['https://nhbank-login.top', 'nhbank.com'],
    ['https://icloud-login.top', 'icloud.com'],
    ['https://naevr-login.com', 'naver.com'],
    ['https://coupang-event.top', 'coupang.com'],
  ])('%s → %s', (url, official) => expect(analyzeUrl(url, DEFAULT_BRANDS)[0]?.official).toBe(official));
});

it.each([
  ['naver.com.login-check.top', 'naver.com.', 'login-check.top'],
  ['www.shop.co.kr', 'www.', 'shop.co.kr'],
  ['naver-login.github.io', '', 'naver-login.github.io'],
  ['a.kb-bank.pages.dev', 'a.', 'kb-bank.pages.dev'],
  ['203.0.113.7', '', '203.0.113.7'],
])('주소에서 진짜 이름 나누기: %s', (host, front, name) => {
  expect(splitHost(host)).toEqual([front, name]);
});

it('긴 앞부분은 줄이고 진짜 이름은 그대로 보여 준다', () => {
  const [front, name] = shownHost(`www.naver.com-secure.${'a'.repeat(60)}.account-check.fake-shop.co.kr`);
  expect(front.length).toBeLessThan(37);
  expect(front.startsWith('www.naver.com-secure.')).toBe(true);
  expect(name).toBe('fake-shop.co.kr');
  expect(shownHost('naver.com.login-check.top')).toEqual(['naver.com.', 'login-check.top']);
});

it('계열사와 대학은 조용하고, 그 이름을 흉내 낸 주소는 경고한다 (서버 test_domain.py와 같은 주소)', () => {
  const hit = (host: string) => analyzeUrl(`https://${host}/`, DEFAULT_BRANDS).length > 0;
  expect(['kakaopage.com', 'toss.tech', 'www.coupang.jobs', 'www.shinhangroup.com', 'nonghyupmall.com', 'epost.kr', 'www.shinhan.ac.kr'].filter(hit)).toEqual([]);
  const fake = ['shinhan.hacked.ac.kr', 'kakaopage-event.com', 'toss.tech.login-check.top', 'coupang-jobs.com', 'shinhan-ac.kr', 'epost-kr.com'];
  expect(fake.filter(hit)).toEqual(fake);
});

describe('서비스 이름과 흔한 낱말', () => {
  it.each([
    'https://gov24-support.click/',
    'https://meta-appeal.click/',
    'https://facebook-support.center/',
    'https://microsoft-alert.support/',
    'https://x-verify-badge.com/',
    'https://telegram-premium.gift/',
    'https://discord-nitro.gift/',
    'https://steam-trade.click/',
    'https://binance-kyc.top/',
    'https://bithumb-airdrop.site/',
    'https://ledger-live.support/',
    'https://danggeun-pay.xyz/',
    'https://fss-go.click/',
    'https://koreapost-kr.top/',
    'https://min-saeng.click/',
    'https://sobi-coupon.shop/',
    'https://unipass-kr.click/',
    'https://meta-verify.top/',
    'https://ledger-support.com/',
    'https://telegram-gift.support/',
    'https://binance-airdrop.com/',
    'https://okx-kyc.com/',
    'https://instagram-badge-verify.com/',
    'https://spo-go.top/',
    'https://nhis-go.xyz/',
    'https://minsaeng-coupon.shop/',
    'https://min-saeng24.top/',
    'https://sobi-coupon24.click/',
    'https://unipass-pay.top/',
    'https://koreapost-kr.com/',
    'https://gwanse-pay.top/',
    'https://tong-gwan.click/',
    'https://danggeun-event.top/',
    'https://steam-gift.shop/',
  ])('%s 는 의심한다', (url) => {
    expect(analyzeUrl(url, DEFAULT_BRANDS).length).toBeGreaterThan(0);
  });
  it.each([
    'https://help.naver.com/',
    'https://support.toss.im/',
    'https://pay.kakao.com/',
    'https://www.gov.kr/',
    'https://hometax.go.kr/',
    'https://ems.epost.go.kr/',
    'https://www.cjlogistics.com/',
    'https://www.hanjin.com/',
    'https://help.netflix.com/',
    'https://help.disneyplus.com/',
    'https://help.instagram.com/',
    'https://transparency.meta.com/',
    'https://www.facebook.com/',
    'https://support.tiktok.com/',
    'https://support.apple.com/',
    'https://support.microsoft.com/',
    'https://help.x.com/',
    'https://telegram.org/',
    'https://discord.com/',
    'https://store.steampowered.com/',
    'https://upbit.com/',
    'https://www.binance.com/',
    'https://www.bithumb.com/',
    'https://www.ledger.com/',
    'https://www.musinsa.com/',
    'https://www.coupang.com/',
    'https://www.11st.co.kr/',
    'https://www.baemin.com/',
    'https://www.daangn.com/',
    'https://m.bunjang.co.kr/',
    'https://web.joongna.com/',
    'https://obank.kbstar.com/',
    'https://www.shinhancard.com/',
    'https://banking.nonghyup.com/',
    'https://www.police.go.kr/',
    'https://www.fss.or.kr/',
    'https://unipass.customs.go.kr/',
    'https://www.meta.com/',
    'https://metacritic.com/',
    'https://supportive.com/',
    'https://coupon-network.com/',
    'https://safe-t.com/',
    'https://gift-ideas.co.kr/',
    'https://verified.org/',
    'https://trade-news.com/',
    'https://parcelforce.com/',
    'https://penpal-world.net/',
    'https://obituaries.com/',
    'https://customer-care.org/',
    'https://dangeun-farm.kr/',
    'https://kyc-chain.com/',
    'https://meta-analysis.com/',
    'https://metasupport.io/',
    'https://ledger-accounting.com/',
    'https://general-ledger.com/',
    'https://badge-shop.com/',
    'https://name-badge.kr/',
    'https://x-ray-support.com/',
    'https://unipass.com/',
    'https://gift-support.com/',
    'https://live-support.com/',
    'https://pokemon-go.club/',
    'https://gogo-police.com/',
    'https://go-travel.site/',
    'https://let-go.club/',
    'https://premium-gift.com/',
    'https://trade-support.com/',
    'https://nitro-gym.com/',
    'https://danggeun.com/',
    'https://danggeun-farm.kr/',
    'https://koreapostcard.com/',
    'https://discord.gift/',
    'https://steam-deck.guide/',
    'https://apple-farm.shop/',
    'https://meta-verse.shop/',
    'https://tonggwan-dong.kr/',
    'https://samsung-tradein.com/',
    'https://amazon-river.travel/',
  ])('%s 는 조용하다', (url) => {
    expect(analyzeUrl(url, DEFAULT_BRANDS)).toEqual([]);
  });
});

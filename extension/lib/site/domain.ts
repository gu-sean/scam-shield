/**
 * 로컬 규칙: 서버에 묻기 전에 확장 안에서 URL을 거름
 * backend/app/detection/domain.py 와 같은 규칙임. 한쪽을 바꾸면 다른 쪽도 맞춤
 */
import type { Brand } from './brands';

const TWO_LEVEL_SUFFIXES = new Set([
  'co.kr', 'or.kr', 'go.kr', 'ac.kr', 'ne.kr', 're.kr', 'pe.kr', 'ms.kr', 'co.uk', 'com.cn', 'co.jp',
]);

const HOMOGLYPHS: [string, string][] = [
  ['rn', 'm'], ['vv', 'w'], ['0', 'o'], ['1', 'l'], ['3', 'e'], ['5', 's'], ['4', 'a'],
];

export type LocalSignalCode =
  | 'TYPOSQUAT'
  | 'BRAND_IN_DOMAIN'
  | 'IP_HOST'
  | 'IP_LIKE_HOST'
  | 'GOV_LOOKALIKE'
  | 'LURE_HOST'
  | 'USERINFO_HOST'
  | 'HOMOGLYPH_HOST'
  | 'BLOCKLIST_PREFIX'
  // 로그인 화면 내용 검사 (lib/site/page.ts)
  | 'PAGE_BRAND_MISMATCH'
  | 'PAGE_COPIES_BRAND'
  | 'ASKS_ALL_SECRETS'
  | 'FORM_POSTS_ELSEWHERE'
  | 'BRAND_IN_PATH';

export interface LocalSignal {
  code: LocalSignalCode;
  message: string;
  brand?: Brand;
  /** 흉내 낸 이름과 가장 가까운 공식 도메인 */
  official?: string;
}

export function extractHost(url: string): string {
  try {
    const withScheme = url.includes('://') ? url : `http://${url}`;
    return new URL(withScheme).hostname.toLowerCase().replace(/\.$/, '').replace(/^www\./, '');
  } catch {
    return '';
  }
}

export function registrableDomain(host: string): string {
  const labels = host.split('.');
  if (labels.length >= 3 && TWO_LEVEL_SUFFIXES.has(labels.slice(-2).join('.'))) {
    return labels.slice(-3).join('.');
  }
  return labels.slice(-2).join('.');
}

/** 누구나 앞부분을 골라 쓰는 무료 호스팅. 여기서는 바로 앞 이름까지가 그 사이트의 이름임 */
const SHARED_HOSTS = new Set([
  'github.io', 'gitlab.io', 'vercel.app', 'netlify.app', 'pages.dev', 'workers.dev', 'web.app', 'firebaseapp.com',
  'herokuapp.com', 'onrender.com', 'glitch.me', 'weebly.com', 'wixsite.com', 'blogspot.com', 'tistory.com',
  'imweb.me', 'cafe24.com', 'modoo.at', 'sslip.io', 'nip.io', 'duckdns.org', 'ngrok.io', 'ngrok-free.app',
]);

/** 주소를 [꾸밀 수 있는 앞부분, 사이트의 진짜 이름]으로 나눔. naver.com.login-check.top의 이름은 login-check.top임 */
export function splitHost(host: string): [string, string] {
  if (/^[\d.]+$/.test(host) || host.includes('[')) return ['', host];
  let name = registrableDomain(host);
  if (SHARED_HOSTS.has(name)) name = host.split('.').slice(-(name.split('.').length + 1)).join('.');
  return [host.slice(0, host.length - name.length), name];
}

/** 화면에 보여 줄 주소. 긴 앞부분은 가운데를 줄임: 가짜 주소는 앞을 길게 늘여 진짜 이름을 화면 밖으로 밀어냄 */
export function shownHost(host: string): [string, string] {
  const [front, name] = splitHost(host);
  return [front.length > 36 ? `${front.slice(0, 22)}…${front.slice(-12)}` : front, name];
}

export function isOfficial(host: string, brand: Brand): boolean {
  return brand.official_domains.some((d) => host === d || host.endsWith(`.${d}`));
}

function normalize(label: string): string {
  return HOMOGLYPHS.reduce((s, [from, to]) => s.split(from).join(to), label);
}

/** 인접 문자 뒤바뀜(naevr)도 1로 세는 편집 거리 */
export function editDistance(a: string, b: string): number {
  const width = b.length + 1;
  const d = new Array<number>((a.length + 1) * width).fill(0);
  const at = (i: number, j: number) => d[i * width + j] ?? 0;
  for (let i = 0; i <= a.length; i++) d[i * width] = i;
  for (let j = 0; j <= b.length; j++) d[j] = j;
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      const cost = a[i - 1] === b[j - 1] ? 0 : 1;
      let best = Math.min(at(i - 1, j) + 1, at(i, j - 1) + 1, at(i - 1, j - 1) + cost);
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) {
        best = Math.min(best, at(i - 2, j - 2) + 1);
      }
      d[i * width + j] = best;
    }
  }
  return at(a.length, b.length);
}

const IPV4 = /^\d{1,3}(\.\d{1,3}){3}$/;
// 192.168.0.1.ip-verify.net처럼 앞 네 칸을 IP 주소로 채운 도메인 (서버 domain.py와 같음)
const IP_LIKE_PREFIX = /^((25[0-5]|2[0-4]\d|1?\d?\d)\.){4}[^.]/;

// 한국 정부 기관은 go.kr만 씀: '한국'과 기관 이름을 붙이고도 .kr이 아닌 주소 (서버 domain.py와 같음)
const GOV_WORDS = new Set([
  'police', 'gov', 'govt', 'government', 'court', 'scourt', 'spo', 'prosecutor', 'nts', 'minwon', 'gov24', 'fss', 'fsc', 'moj',
  'post',
]);
// 브랜드와 한 글자 차이지만 흔한 영어 낱말 (서버 domain.py와 같음)
const COMMON_WORDS = new Set(['post', 'never', 'carrot']);
const KOREA_WORDS = new Set(['kr', 'korea', 'korean']);

function govLookalike(host: string): boolean {
  if (host.endsWith('.kr')) return false;
  const words = host.split('.').slice(0, -1).flatMap((l) => l.split('-'));
  if (words.some((w) => dropDigits(w) === 'minwon')) return true; // 우리말 '민원'
  return words.some((w) => GOV_WORDS.has(w)) && words.some((w) => KOREA_WORDS.has(w));
}

const dropDigits = (s: string) => s.replace(/\d+$/, '');

// 값싸게 쓰고 버리는 도메인에 과태료·부고·결제 이름을 붙인 주소 (서버 domain.py와 같음)
const CHEAP_TLDS = new Set([
  'top', 'xyz', 'cyou', 'vip', 'icu', 'cfd', 'sbs', 'click', 'buzz', 'shop', 'store', 'site', 'online', 'live', 'club', 'help',
  'info', 'link', 'cc', 'me', 'life', 'fun', 'pro', 'work', 'space', 'website', 'rest', 'bar', 'lol',
]);
const LURE_NAMES = new Set(['efine', 'wetax', 'epeople', 'bugo', 'bugojang', 'gwataeryo', 'npay', 'safepay', 'kbank', 'minsaeng', 'sobicoupon', 'jiwongeum', 'gwanse', 'tonggwan', 'unipass', 'koreapost']);

/** 하이픈으로 쪼갠 이름을 이어 붙인 것: "woori-bank-event" → wooribank, wooribankevent, bankevent */
function joinedTokens(label: string): string[] {
  const parts = label.split('-').slice(0, 8);
  const out: string[] = [];
  for (let i = 0; i < parts.length; i++) {
    for (let j = i + 2; j <= parts.length; j++) out.push(parts.slice(i, j).join(''));
  }
  return out;
}

function lureName(host: string): boolean {
  const labels = host.split('.');
  if (!CHEAP_TLDS.has(labels.at(-1) ?? '')) return false;
  const names = labels.slice(0, -1).flatMap((l) => [...l.split('-'), ...joinedTokens(l)]);
  return names.some((n) => LURE_NAMES.has(dropDigits(n)) || n.startsWith('npay'));
}

/** 브랜드 목록에 없는 큰 서비스. 로그인·결제를 부추기는 말이 하이픈으로 붙었을 때만 봄 (서버 _disguise와 같게) */
const BIG_SERVICES = new Set(
  'google gmail youtube facebook whatsapp telegram tiktok paypal amazon microsoft outlook binance aliexpress temu lotteon gmarket 11st steam discord kepco ssg interpark dhl fedex chatgpt openai disneyplus tving wavve watcha yanolja goodchoice airbnb agoda ticketlink yes24 skt uplus office365 microsoft365 onedrive linkedin samsung coinone korbit gopax bybit okx metamask trustwallet coinbase nps nhis hometax wetax efine minwon gov24 epost ebay musinsa zigzag oliveyoung baemin yogiyo spotify icloud apple netflix instagram danggeun koreapost unipass'.split(' '),
);
const LOGIN_WORDS = new Set(
  'login signin verify verification account support secure security kr event gift refund help billing update pay payment auth cs unlock recovery copyright police gov usim esim renew renewal cancel id kyc airdrop appeal'.split(' '),
);
/** 흔한 낱말이기도 한 이름. 계정을 노리는 말과 함께일 때만 봄 (meta-appeal.click, ledger-live.support) */
const VAGUE_SERVICES = new Set(['meta', 'ledger']);
const ACCOUNT_WORDS = new Set('appeal copyright verify verification unlock recovery support kyc airdrop'.split(' '));
const BADGE_WORDS = new Set(['verify', 'verified', 'verification', 'blue']);
/** 기관 약칭에 go를 이어 go.kr처럼 보이게 한 이름 (fss-go.click) */
const AGENCIES = new Set('fss spo nps nhis nts kisa fsc police customs moel mois epost'.split(' '));

/** 유심 교체 사칭 (kt-usim.top). 통신사 이름은 짧아 이 말과 함께일 때만 봄 */
const TELECOMS = new Set(['kt', 'skt', 'lg', 'lgu', 'uplus', 'tworld']);
/** 앞부분에 고객사 주소를 그대로 쓰는 전송망 */
const DELIVERY_NETWORKS = new Set(
  'akamaized.net akamai.net edgekey.net edgesuite.net akadns.net cloudflare.net cloudfront.net fastly.net cdngc.net gccdn.net amazonaws.com azurefd.net trafficmanager.net'.split(' '),
);

/** 값싸게 쓰고 버리는 도메인에서만 함께 보는 말 (dhl-korea.top) */
const SHOP_WORDS = new Set('korea ticket shop mall sale outlet parcel track tracking delivery customs center coupon nitro premium trade'.split(' '));

/** 주소 뒷부분을 속이는 이름이면 그 까닭 */
function disguise(host: string): string | null {
  const reg = registrableDomain(host);
  if (/\.(go|ac)\.kr$/.test(reg)) return null;
  const name = reg.split('.')[0] ?? '';
  const before = host.slice(0, -reg.length).split('.').filter((x) => x && x !== 'www' && x !== 'm');
  if (before.length && /^(com|net|kr)-/.test(name)) return `앞부분은 꾸밈이고 실제 주소는 '${reg}'입니다`;
  // paypal.com.account-check.net: 진짜 주소를 앞부분에 통째로 넣음
  const inner = /(?:^|\.)([a-z0-9-]+)\.(?:com|net|kr|co\.kr|or\.kr|go\.kr|co\.jp)\.$/.exec(host.slice(0, -reg.length))?.[1];
  if (inner && BIG_SERVICES.has(inner.replace(/\d+$/, '')) && !DELIVERY_NETWORKS.has(reg)) {
    return `앞부분은 꾸밈이고 실제 주소는 '${reg}'입니다`;
  }
  if (/-(go|or|co)-?kr(-|$)/.test(name) || (reg.endsWith('.kr') && /-(go|or)$/.test(name))) {
    return '기관·회사 주소(go.kr, or.kr, co.kr)처럼 보이게 하이픈으로 이은 주소입니다';
  }
  const words = name.split('-').flatMap((w) => [w, w.replace(/\d+$/, '')]);
  if (words.some((w) => TELECOMS.has(w)) && words.some((w) => w === 'usim' || w === 'esim')) {
    return '통신사 이름에 유심 교체 같은 말을 붙인 주소입니다';
  }
  const tld = reg.split('.').at(-1) ?? '';
  const cheap = CHEAP_TLDS.has(tld);
  if (name.includes('-') && ['gift', 'support', 'help'].includes(tld)) words.push(tld); // telegram-premium.gift, microsoft-alert.support
  if (words.includes('badge') && words.some((w) => BADGE_WORDS.has(w))) {
    return '계정 인증 배지를 준다며 로그인하게 하는 이름의 주소입니다';
  }
  if (cheap && words.includes('go') && words.some((w) => AGENCIES.has(w))) {
    return '기관·회사 주소(go.kr, or.kr, co.kr)처럼 보이게 하이픈으로 이은 주소입니다';
  }
  if (words.some((w) => VAGUE_SERVICES.has(w)) && words.some((w) => ACCOUNT_WORDS.has(w))) {
    return '유명 서비스 이름에 로그인·결제 같은 말을 붙인 주소입니다';
  }
  if (words.some((w) => BIG_SERVICES.has(w)) && words.some((w) => LOGIN_WORDS.has(w) || (cheap && SHOP_WORDS.has(w)))) {
    return '유명 서비스 이름에 로그인·결제 같은 말을 붙인 주소입니다';
  }
  return null;
}

/** 브랜드 이름을 하이픈으로 쪼갠 주소(woori-bank.top). 짧은 이름은 딱 맞을 때만 봄 */
function splitKeyword(host: string, keyword: string): boolean {
  if (keyword.length < 5) return false;
  return host
    .split('.')
    .filter((l) => l.includes('-'))
    .flatMap(joinedTokens)
    .some((n) => (keyword.length < 7 ? dropDigits(n) === dropDigits(keyword) : n.startsWith(keyword)));
}

/** '@' 앞에 도메인처럼 보이는 것을 넣은 주소: https://www.naver.com@evil.top (실제로는 evil.top으로 감) */
function domainInUserinfo(url: string): boolean {
  try {
    const u = new URL(url.includes('://') ? url : `http://${url}`);
    return u.username.includes('.');
  } catch {
    return false;
  }
}

/** RFC 3492 punycode 디코더. 브라우저는 호스트를 xn--로 바꿔 주므로 원래 글자를 보려면 되돌려야 함 */
export function punycodeDecode(input: string): string {
  const base = 36, tMin = 1, tMax = 26, skew = 38, damp = 700;
  const out: number[] = [];
  const delim = input.lastIndexOf('-');
  for (let j = 0; j < Math.max(delim, 0); j++) out.push(input.charCodeAt(j));
  let n = 128, i = 0, bias = 72;
  const adapt = (delta: number, numPoints: number, first: boolean) => {
    delta = first ? Math.floor(delta / damp) : delta >> 1;
    delta += Math.floor(delta / numPoints);
    let k = 0;
    while (delta > ((base - tMin) * tMax) >> 1) {
      delta = Math.floor(delta / (base - tMin));
      k += base;
    }
    return k + Math.floor(((base - tMin + 1) * delta) / (delta + skew));
  };
  for (let idx = delim > 0 ? delim + 1 : 0; idx < input.length; ) {
    const oldi = i;
    for (let w = 1, k = base; ; k += base) {
      if (idx >= input.length) throw new Error('bad punycode');
      const c = input.charCodeAt(idx++);
      const digit = c - 48 < 10 ? c - 22 : c - 65 < 26 ? c - 65 : c - 97 < 26 ? c - 97 : base;
      if (digit >= base) throw new Error('bad punycode');
      i += digit * w;
      const t = k <= bias ? tMin : k >= bias + tMax ? tMax : k - bias;
      if (digit < t) break;
      w *= base - t;
    }
    bias = adapt(i - oldi, out.length + 1, oldi === 0);
    n += Math.floor(i / (out.length + 1));
    i %= out.length + 1;
    out.splice(i++, 0, n);
  }
  return String.fromCodePoint(...out);
}

function unicodeHost(host: string): string {
  return host
    .split('.')
    .map((l) => {
      if (!l.startsWith('xn--')) return l;
      try {
        return punycodeDecode(l.slice(4));
      } catch {
        return l;
      }
    })
    .join('.');
}

// 라틴 글자와 똑같이 보이는 키릴·그리스 글자. 서버 _CONFUSABLES와 같음
const CONFUSABLES: Record<string, string> = {
  а: 'a', е: 'e', о: 'o', р: 'p', с: 'c', у: 'y', х: 'x', і: 'i', ј: 'j', ѕ: 's',
  ԁ: 'd', һ: 'h', ӏ: 'l', ԛ: 'q', ԝ: 'w', к: 'k', м: 'm', н: 'h', т: 't', в: 'b',
  ο: 'o', α: 'a', ν: 'v', ρ: 'p', ε: 'e', ι: 'i', κ: 'k', τ: 't', υ: 'u', χ: 'x',
  ı: 'i', ɡ: 'g', ⅼ: 'l',
};
const NON_ASCII = /[^\x00-\x7f]/;
const HANGUL_NAME = /^[가-힣]{2,}$/;

const KOREAN_PARTS: [string, string][] = [['뱅크', 'bank'], ['은행', 'bank'], ['페이', 'pay'], ['카드', 'card']];

/**
 * 흉내 낸 이름과 가장 가까운 공식 도메인: kakao-bank.top은 kakao.com이 아니라 kakaobank.com
 * (서버 domain.py nearest_official과 같음)
 */
export function nearestOfficial(host: string, brand: Brand): string {
  const first = brand.official_domains[0] ?? brand.name;
  const nameOf = (domain: string) => domain.split('.')[0] ?? '';
  const names = new Map([...brand.official_domains].reverse().map((d) => [nameOf(d), d]));
  names.delete(nameOf(first));
  if (names.size === 0) return first;
  let shown = [...unicodeHost(host)].map((ch) => CONFUSABLES[ch] ?? ch).join('');
  if (brand.keywords[0]) shown = shown.split(brand.name).join(brand.keywords[0]);
  for (const [korean, english] of KOREAN_PARTS) shown = shown.split(korean).join(english);
  const raw = shown.split('.').flatMap((l) => [...l.split('-'), ...joinedTokens(l)]);
  const runs = [...raw, ...raw.map(normalize)];
  const longest = [...names.keys()].sort((a, b) => b.length - a.length || (a < b ? -1 : 1));
  // kakaopaysecure는 kakaopaysec(증권)이 아니라 kakaopay다: 다른 이름을 늘인 것은 딱 맞을 때만 봄
  const short = longest.filter((n) => !longest.some((o) => n !== o && n.startsWith(o)));
  const name =
    longest.find((n) => runs.includes(n)) ??
    short.find((n) => runs.some((r) => r.includes(n))) ??
    short.find((n) => n.length >= 8 && runs.some((r) => Math.abs(r.length - n.length) <= 1 && editDistance(r, n) === 1));
  return (name && names.get(name)) || first;
}

/** 다른 나라 글자로 브랜드 이름을 흉내 낸 주소(nаver.com)와 한글 브랜드 이름 주소(카카오뱅크.com) */
function lookalikeLetters(host: string, brands: Brand[]): LocalSignal[] {
  const shown = unicodeHost(host);
  if (!NON_ASCII.test(shown)) return [];
  const skeleton = [...shown].map((ch) => CONFUSABLES[ch] ?? ch).join('');
  const labels = skeleton.split('.');
  for (const brand of brands) {
    const official = nearestOfficial(host, brand);
    if (
      !NON_ASCII.test(skeleton) &&
      (isOfficial(skeleton, brand) || brand.keywords.some((k) => labels.some((l) => l.includes(k))))
    ) {
      return [{ code: 'HOMOGLYPH_HOST', message: `다른 나라 글자로 '${official}'을 흉내 낸 주소입니다`, brand, official }];
    }
    const name = brand.name.replace(/ /g, '');
    if (HANGUL_NAME.test(name) && labels.some((l) => l.includes(name))) {
      return [
        {
          code: 'BRAND_IN_DOMAIN',
          message: `'${brand.name}' 이름이 들어 있지만 공식 주소(${official})가 아닙니다`,
          brand,
          official,
        },
      ];
    }
  }
  return [];
}

export function analyzeUrl(url: string, brands: Brand[]): LocalSignal[] {
  const host = extractHost(url);
  if (!host) return [];
  if (IPV4.test(host) || host.startsWith('[')) {
    return [{ code: 'IP_HOST', message: '사이트 이름 없이 숫자로 된 주소입니다' }];
  }
  if (brands.some((b) => isOfficial(host, b))) return [];
  if (domainInUserinfo(url)) {
    return [{ code: 'USERINFO_HOST', message: "'@' 앞의 주소는 꾸밈이고 실제로는 다른 사이트로 갑니다" }];
  }
  if (IP_LIKE_PREFIX.test(host)) {
    return [{ code: 'IP_LIKE_HOST', message: '숫자로 된 주소처럼 보이게 꾸민 주소입니다' }];
  }
  if (govLookalike(host)) {
    return [{ code: 'GOV_LOOKALIKE', message: '한국 정부 기관 이름을 단 주소지만 기관 주소(go.kr)가 아닙니다' }];
  }
  const lookalike = lookalikeLetters(host, brands);
  if (lookalike.length) return lookalike;

  // 정부·대학만 등록하는 주소는 그 이름을 의심하지 않음 (shinhan.ac.kr은 신한대학교). 앞에 붙인 이름은 그대로 봄
  const registrable = registrableDomain(host);
  const institution = /\.(go|ac)\.kr$/.test(registrable);
  const tokens = institution ? [] : (registrable.split('.')[0] ?? '').split('-');
  const labels = (institution ? host.slice(0, -registrable.length) : host).split('.');
  const signals: LocalSignal[] = [];

  for (const brand of brands) {
    const official = nearestOfficial(host, brand);
    for (const keyword of brand.keywords) {
      if (labels.some((l) => l.includes(keyword)) || (!institution && splitKeyword(host, keyword))) {
        signals.push({
          code: 'BRAND_IN_DOMAIN',
          message: `'${brand.name}' 이름이 들어 있지만 공식 주소(${official})가 아닙니다`,
          brand,
          official,
        });
        break;
      }
      // 4글자 이하 키워드는 한 글자만 달라도 흔한 영어 단어가 된다(toss → boss). 그래서 철자 변형만 봄
      // 7글자까지는 한 글자 차이만 봄 (두 글자면 joongang.co.kr이 joongna로 걸림). 서버 _max_distance와 같게
      const maxDistance = brand.fuzzy === false || keyword.length <= 4 ? 0 : keyword.length <= 7 ? 1 : 2;
      const close = tokens.some((t) => {
        if (t.length < 3 || COMMON_WORDS.has(t)) return false;
        // 편집 거리는 길이 차보다 작을 수 없음. 아주 긴 라벨(1만 자)과 일일이 재지 않음
        if (normalize(t) === keyword) return true;
        if (Math.abs(t.length - keyword.length) > maxDistance) return false;
        const dist = editDistance(t, keyword);
        return normalize(t) === keyword || (dist > 0 && dist <= maxDistance);
      });
      if (close) {
        signals.push({ code: 'TYPOSQUAT', message: `'${official}'과 철자가 비슷한 주소입니다`, brand, official });
        break;
      }
    }
  }
  const trick = signals.length === 0 ? disguise(host) : null;
  if (trick) signals.push({ code: 'LURE_HOST', message: trick });
  if (signals.length === 0 && lureName(host)) {
    signals.push({ code: 'LURE_HOST', message: '과태료·부고·결제 사기 문자에 자주 쓰이는 이름의 주소입니다' });
  }
  return signals;
}

/** 호스트 SHA-256의 앞부분. 서버 /v1/blocklist/prefixes 와 같은 계산임 (backend/app/stores/blocklist.py host_hash) */
export async function hostPrefix(host: string, hexLen: number): Promise<string> {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(host));
  return [...new Uint8Array(buf)]
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
    .slice(0, hexLen);
}

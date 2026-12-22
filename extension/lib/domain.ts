/**
 * 1단계 로컬 규칙: 서버에 묻기 전에 확장 안에서 URL을 거른다.
 * backend/app/detection/domain.py 와 같은 규칙이다. 한쪽을 바꾸면 다른 쪽도 맞춘다.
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
  | 'USERINFO_HOST'
  | 'HOMOGLYPH_HOST'
  | 'BLOCKLIST_PREFIX'
  // 로그인 화면 내용 검사 (lib/page.ts)
  | 'PAGE_BRAND_MISMATCH'
  | 'PAGE_COPIES_BRAND'
  | 'ASKS_ALL_SECRETS'
  | 'FORM_POSTS_ELSEWHERE'
  | 'BRAND_IN_PATH';

export interface LocalSignal {
  code: LocalSignalCode;
  message: string;
  brand?: Brand;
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
// 192.168.0.1.ip-verify.net처럼 앞 네 칸을 IP 주소로 채운 도메인 (서버 domain.py와 같다)
const IP_LIKE_PREFIX = /^((25[0-5]|2[0-4]\d|1?\d?\d)\.){4}[^.]/;

// 한국 정부 기관은 go.kr만 쓴다: '한국'과 기관 이름을 붙이고도 .kr이 아닌 주소 (서버 domain.py와 같다)
const GOV_WORDS = new Set([
  'police', 'gov', 'govt', 'government', 'court', 'scourt', 'spo', 'prosecutor', 'nts', 'minwon', 'gov24', 'fss', 'fsc', 'moj',
]);
const KOREA_WORDS = new Set(['kr', 'korea', 'korean']);

function govLookalike(host: string): boolean {
  if (host.endsWith('.kr')) return false;
  const words = host.split('.').slice(0, -1).flatMap((l) => l.split('-'));
  return words.some((w) => GOV_WORDS.has(w)) && words.some((w) => KOREA_WORDS.has(w));
}

/** '@' 앞에 도메인처럼 보이는 것을 넣은 주소: https://www.naver.com@evil.top (실제로는 evil.top으로 간다) */
function domainInUserinfo(url: string): boolean {
  try {
    const u = new URL(url.includes('://') ? url : `http://${url}`);
    return u.username.includes('.');
  } catch {
    return false;
  }
}

/** RFC 3492 punycode 디코더. 브라우저는 호스트를 xn--로 바꿔 주므로 원래 글자를 보려면 되돌려야 한다 */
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

// 라틴 글자와 똑같이 보이는 키릴·그리스 글자. 서버 _CONFUSABLES와 같다
const CONFUSABLES: Record<string, string> = {
  а: 'a', е: 'e', о: 'o', р: 'p', с: 'c', у: 'y', х: 'x', і: 'i', ј: 'j', ѕ: 's',
  ԁ: 'd', һ: 'h', ӏ: 'l', ԛ: 'q', ԝ: 'w', к: 'k', м: 'm', н: 'h', т: 't', в: 'b',
  ο: 'o', α: 'a', ν: 'v', ρ: 'p', ε: 'e', ι: 'i', κ: 'k', τ: 't', υ: 'u', χ: 'x',
  ı: 'i', ɡ: 'g', ⅼ: 'l',
};
const NON_ASCII = /[^\x00-\x7f]/;
const HANGUL_NAME = /^[가-힣]{2,}$/;

/** 다른 나라 글자로 브랜드 이름을 흉내 낸 주소(nаver.com)와 한글 브랜드 이름 주소(카카오뱅크.com) */
function lookalikeLetters(host: string, brands: Brand[]): LocalSignal[] {
  const shown = unicodeHost(host);
  if (!NON_ASCII.test(shown)) return [];
  const skeleton = [...shown].map((ch) => CONFUSABLES[ch] ?? ch).join('');
  const labels = skeleton.split('.');
  for (const brand of brands) {
    const official = brand.official_domains[0] ?? brand.name;
    if (
      !NON_ASCII.test(skeleton) &&
      (isOfficial(skeleton, brand) || brand.keywords.some((k) => labels.some((l) => l.includes(k))))
    ) {
      return [{ code: 'HOMOGLYPH_HOST', message: `다른 나라 글자로 '${official}'을 흉내 낸 주소입니다`, brand }];
    }
    const name = brand.name.replace(/ /g, '');
    if (HANGUL_NAME.test(name) && labels.some((l) => l.includes(name))) {
      return [
        { code: 'BRAND_IN_DOMAIN', message: `'${brand.name}' 이름이 들어 있지만 공식 도메인(${official})이 아닙니다`, brand },
      ];
    }
  }
  return [];
}

export function analyzeUrl(url: string, brands: Brand[]): LocalSignal[] {
  const host = extractHost(url);
  if (!host) return [];
  if (IPV4.test(host) || host.startsWith('[')) {
    return [{ code: 'IP_HOST', message: '도메인 이름 대신 IP 주소로 된 사이트입니다' }];
  }
  if (brands.some((b) => isOfficial(host, b))) return [];
  if (domainInUserinfo(url)) {
    return [{ code: 'USERINFO_HOST', message: "'@' 앞의 주소는 꾸밈이고 실제로는 다른 사이트로 갑니다" }];
  }
  if (IP_LIKE_PREFIX.test(host)) {
    return [{ code: 'IP_LIKE_HOST', message: 'IP 주소처럼 보이게 꾸민 도메인입니다' }];
  }
  if (govLookalike(host)) {
    return [{ code: 'GOV_LOOKALIKE', message: '한국 정부 기관 이름을 단 주소지만 기관 주소(go.kr)가 아닙니다' }];
  }
  const lookalike = lookalikeLetters(host, brands);
  if (lookalike.length) return lookalike;

  const tokens = (registrableDomain(host).split('.')[0] ?? '').split('-');
  const labels = host.split('.');
  const signals: LocalSignal[] = [];

  for (const brand of brands) {
    const official = brand.official_domains[0] ?? brand.name;
    for (const keyword of brand.keywords) {
      if (labels.some((l) => l.includes(keyword))) {
        signals.push({
          code: 'BRAND_IN_DOMAIN',
          message: `'${brand.name}' 이름이 들어 있지만 공식 도메인(${official})이 아닙니다`,
          brand,
        });
        break;
      }
      // 4글자 이하 키워드는 한 글자만 달라도 흔한 영어 단어가 된다(toss → boss). 그래서 철자 변형만 본다
      // 7글자까지는 한 글자 차이만 본다 (두 글자면 joongang.co.kr이 joongna로 걸린다). 서버 _max_distance와 같게
      const maxDistance = brand.fuzzy === false || keyword.length <= 4 ? 0 : keyword.length <= 7 ? 1 : 2;
      const close = tokens.some((t) => {
        if (t.length < 3) return false;
        // 편집 거리는 길이 차보다 작을 수 없다. 아주 긴 라벨(1만 자)과 일일이 재지 않는다
        if (normalize(t) === keyword) return true;
        if (Math.abs(t.length - keyword.length) > maxDistance) return false;
        const dist = editDistance(t, keyword);
        return normalize(t) === keyword || (dist > 0 && dist <= maxDistance);
      });
      if (close) {
        signals.push({ code: 'TYPOSQUAT', message: `'${official}'과 철자가 비슷한 도메인입니다`, brand });
        break;
      }
    }
  }
  return signals;
}

/** 호스트 SHA-256의 앞부분. 서버 /v1/blocklist/prefixes 와 같은 계산이다 (backend/app/blocklist.py host_hash). */
export async function hostPrefix(host: string, hexLen: number): Promise<string> {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(host));
  return [...new Uint8Array(buf)]
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
    .slice(0, hexLen);
}

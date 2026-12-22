/**
 * 로그인 화면 내용 검사 (선택 기능, 설정 pageCheck). 주소는 멀쩡한데 안에 가짜 로그인 화면을 심은 사이트를 찾는다.
 * 페이지 내용은 이 안에서만 보고, 걸렸을 때 신호 코드와 주소만 서버로 보낸다. 입력한 값은 읽지 않는다.
 * 코드 이름은 backend/app/pipeline.py PAGE_SIGNALS와 같아야 한다.
 */
import type { Brand } from './brands';
import { extractHost, isOfficial, type LocalSignal, registrableDomain } from './domain';

/** 화면에서 읽은 것. 판정(judgePage)을 브라우저 없이 시험할 수 있게 나눈다 */
export interface PageFacts {
  url: string;
  /** 문서 제목과 og:site_name */
  names: string[];
  hasPassword: boolean;
  /** 비밀번호 칸이 든 폼이 보내는 주소 */
  formActions: string[];
  /** 두 글자~네 글자만 받는 입력칸 수 (보안카드 번호표) */
  shortInputs: number;
  mentionsSecurityCard: boolean;
  /** 링크·그림·스크립트·폼이 가리키는 호스트 (하나에 한 번씩) */
  linkHosts: string[];
}

// 도메인 키워드(naver, kbstar) 말고 화면 제목에 쓰는 이름
const TITLE_NAMES: Record<string, string[]> = {
  카카오: ['카카오톡', '카카오뱅크', '카카오페이', '카카오계정', 'kakaotalk', 'kakaobank'],
  당근: ['당근마켓'],
  토스: ['토스뱅크'],
  KB국민은행: ['국민은행'],
  신한: ['신한은행', '신한카드'],
  NH농협: ['농협', '농협은행', 'nh농협은행', 'nh뱅크'],
  KB국민카드: ['국민카드'],
  국민건강보험: ['국민건강보험공단'],
  '국세청 홈택스': ['홈택스', '국세청'],
  애플: ['apple', 'appleid', 'apple계정'],
};
// 흔한 낱말과 겹치는 이름은 제목에 '로그인'이 함께 있을 때만 본다
const COMMON_WORDS = new Set(['당근', '토스', '애플', '신한', '우체국', 'toss', 'apple', 'karrot', '농협']);
// 회사가 쓰는 도메인이 여러 나라·여러 개라 공식 주소 목록만으로 진짜를 가릴 수 없다
const SKIP_BRANDS = new Set(['DHL', 'LG U+']);

const LOGIN_WORDS = /로그인|log\s?-?in|sign\s?-?in/gi;
const FILLER_WORDS =
  /인터넷\s?뱅킹|개인\s?뱅킹|기업\s?뱅킹|뱅킹|본인\s?(확인|인증)|회원|공식|홈페이지|페이지|화면|서비스|고객\s?센터|안내|환영합니다/g;
// 진짜 은행은 보안카드에서 두 칸만 묻는다. 번호표(30~35칸)를 통째로 묻는 화면만 잡는다
const MIN_CARD_INPUTS = 20;

// 공식 화면을 저장해 베끼면 링크·그림이 공식 사이트를 가리킨 채 남는다. 실제 화면을 재 보니(2026-12-22)
// 공식 화면은 대부분 60% 이상, 보통 로그인 화면은 많아야 6%였다 (간편 로그인·상담 링크)
const MIN_COPIED_LINKS = 5;
const COPIED_SHARE = 0.5;

/** 링크의 절반 이상이 한 브랜드의 공식 사이트로 가면 그 브랜드 */
export function copiedBrand(hosts: string[], brands: Brand[]): Brand | null {
  const need = Math.max(MIN_COPIED_LINKS, hosts.length * COPIED_SHARE);
  return (
    brands.find((b) => !SKIP_BRANDS.has(b.name) && hosts.filter((h) => isOfficial(h, b)).length >= need) ?? null
  );
}

const squash = (s: string) => s.toLowerCase().replace(/[^0-9a-z가-힣+]/g, '');

/** 이름이 '브랜드 + 로그인 같은 말'뿐인지. "네이버 블로그 마케팅 | 로그인"처럼 다른 말이 남으면 아니다 */
export function titleBrand(name: string, brands: Brand[]): Brand | null {
  const hasLogin = name.search(LOGIN_WORDS) >= 0;
  // '|', ':', ' - ' 로 나뉜 조각이 모두 비거나 같은 브랜드여야 한다
  const parts = name
    .replace(LOGIN_WORDS, ' ')
    .replace(FILLER_WORDS, ' ')
    .split(/[|:·>»–—]|\s-\s/)
    .map(squash)
    .filter(Boolean);
  if (parts.length === 0) return null;
  for (const brand of brands) {
    if (SKIP_BRANDS.has(brand.name)) continue;
    const names = [brand.name, ...brand.keywords, ...(TITLE_NAMES[brand.name] ?? [])].map(squash);
    if (parts.every((p) => names.includes(p) && (hasLogin || !COMMON_WORDS.has(p)))) return brand;
  }
  return null;
}

function publicHost(host: string): boolean {
  return host.includes('.') && !/^[\d.]+$/.test(host) && !host.startsWith('[');
}

/** 경고할 만한 신호가 없으면 빈 목록. 약한 신호만 있을 때도 빈 목록이다 (서버에 묻지 않음) */
export function judgePage(facts: PageFacts, brands: Brand[]): LocalSignal[] {
  const host = extractHost(facts.url);
  if (!publicHost(host) || /\.(go|ac)\.kr$/.test(host) || brands.some((b) => isOfficial(host, b))) return [];

  const signals: LocalSignal[] = [];
  const brand = facts.hasPassword
    ? facts.names.map((n) => titleBrand(n, brands)).find((b) => b !== null)
    : undefined;
  if (brand) {
    const official = brand.official_domains[0] ?? brand.name;
    signals.push({
      code: 'PAGE_BRAND_MISMATCH',
      message: `'${brand.name}' 로그인 화면처럼 보이지만 공식 도메인(${official})이 아닙니다`,
      brand,
    });
  }
  const copied = facts.hasPassword ? copiedBrand(facts.linkHosts, brands) : null;
  if (copied) {
    signals.push({
      code: 'PAGE_COPIES_BRAND',
      message: `'${copied.name}' 공식 화면을 베낀 것처럼 링크와 그림이 대부분 공식 사이트를 가리킵니다`,
      brand: copied,
    });
  }
  if (facts.mentionsSecurityCard && facts.shortInputs >= MIN_CARD_INPUTS) {
    signals.push({
      code: 'ASKS_ALL_SECRETS',
      message: '보안카드 번호를 통째로 입력하라고 합니다. 진짜 은행은 이렇게 묻지 않습니다',
    });
  }
  if (signals.length === 0) return [];

  // 아래 둘은 정상 사이트에도 흔하다(통합 로그인, /oauth/kakao). 위 신호가 있을 때만 보탠다
  const elsewhere = facts.formActions.some((a) => {
    const target = extractHost(a);
    return /^https?:/i.test(a) && target !== '' && registrableDomain(target) !== registrableDomain(host);
  });
  if (elsewhere) signals.push({ code: 'FORM_POSTS_ELSEWHERE', message: '입력한 비밀번호가 다른 사이트로 전송됩니다' });

  const words = new URL(facts.url).pathname.toLowerCase().split(/[/._-]+/);
  if (brands.some((b) => b.keywords.some((k) => words.includes(k)))) {
    signals.push({ code: 'BRAND_IN_PATH', message: '주소 뒤쪽에 유명 기관·회사 이름을 넣은 로그인 화면입니다' });
  }
  return signals;
}

function linkHosts(doc: Document): string[] {
  const hosts: string[] = [];
  for (const [selector, attr] of [
    ['a[href], link[href]', 'href'],
    ['img[src], script[src], iframe[src]', 'src'],
    ['form[action]', 'action'],
  ] as const) {
    for (const el of doc.querySelectorAll(selector)) {
      try {
        const url = new URL(el.getAttribute(attr) ?? '', doc.baseURI);
        if (/^https?:$/.test(url.protocol)) hosts.push(url.hostname);
      } catch {
        // 주소가 아닌 값
      }
    }
  }
  return hosts;
}

export function readPage(doc: Document, url: string): PageFacts {
  const passwords = [...doc.querySelectorAll<HTMLInputElement>('input[type="password"]')];
  const forms = new Set(passwords.map((p) => p.form).filter((f) => f !== null));
  const shortInputs = [...doc.querySelectorAll<HTMLInputElement>('input[maxlength]')].filter(
    (i) => i.type !== 'hidden' && i.maxLength >= 2 && i.maxLength <= 4,
  ).length;
  return {
    url,
    names: [doc.title, doc.querySelector('meta[property="og:site_name"]')?.getAttribute('content') ?? ''],
    hasPassword: passwords.length > 0,
    // form.action은 name="action"인 입력칸에 가려질 수 있어 속성을 읽는다
    formActions: [...forms].map((f) => {
      try {
        return new URL(f.getAttribute('action') ?? '', doc.baseURI).href;
      } catch {
        return '';
      }
    }),
    shortInputs,
    linkHosts: passwords.length > 0 ? linkHosts(doc) : [],
    // 본문 전체 글자는 칸이 많을 때만 읽는다
    mentionsSecurityCard:
      shortInputs >= MIN_CARD_INPUTS && /보안\s?카드/.test(doc.body?.textContent ?? ''),
  };
}

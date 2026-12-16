/**
 * 중고거래 게시글 "이 거래 검사".
 *
 * 사이트마다 화면 구조(클래스 이름)는 자주 바뀌므로 그 구조에 기대지 않는다. 게시글 주소 모양으로 글 화면인지만 알아보고,
 * 내용은 검색엔진용 상품 정보(schema.org Product JSON-LD: 이름·설명·가격)에서 읽는다. 중고나라·당근은 이것을 넣는다.
 * 없으면(2026-12 번개장터) 본문 영역 글자를 쓴다. og 메타 태그는 쓰지 않는다: 번개장터는 모든 글에 사이트 소개 문구를 넣는다.
 */

export interface ListingSite {
  name: string;
  hosts: RegExp;
  /** 게시글 하나를 보는 화면의 경로 */
  path: RegExp;
}

export const LISTING_SITES: ListingSite[] = [
  { name: '번개장터', hosts: /(^|\.)bunjang\.co\.kr$/, path: /^\/products\/\d+/ },
  { name: '중고나라', hosts: /(^|\.)joongna\.com$/, path: /^\/product\/\d+/ },
  // 목록 화면(/kr/buy-sell/)은 빼고 글 하나(/kr/buy-sell/<제목-글ID>/)만
  { name: '당근', hosts: /(^|\.)daangn\.com$/, path: /^\/(kr\/buy-sell\/[^/?#]+|articles\/\d+)/ },
  // 실제 브라우저 시험(scripts/e2e.mjs)용. VITE_E2E=1로 빌드할 때만 들어간다 (배포 빌드에는 없음)
  ...(import.meta.env?.VITE_E2E === '1'
    ? [{ name: '시험용 장터', hosts: /^listing\.localhost$/, path: /^\/products\/\d+/ }]
    : []),
];

export function listingSite(url: string): ListingSite | null {
  let u: URL;
  try {
    u = new URL(url);
  } catch {
    return null;
  }
  return LISTING_SITES.find((s) => s.hosts.test(u.hostname) && s.path.test(u.pathname)) ?? null;
}

export interface ListingParts {
  title?: string | null;
  description?: string | null;
  price?: string | null;
  body?: string | null;
}

const MAX = 2000;

function clean(s: string | null | undefined): string {
  return String(s ?? '').replace(/\s+/g, ' ').trim();
}

/** "150000", "150,000원", "9000.0"(당근 JSON-LD) → "150,000원" 꼴. 숫자로 읽을 수 없으면 빈 문자열 */
export function formatPrice(raw: string | null | undefined): string {
  const m = clean(raw).replace(/,/g, '').match(/\d+(\.\d+)?/);
  if (!m) return '';
  return `${Math.round(Number(m[0])).toLocaleString('ko-KR')}원`;
}

/**
 * 서버에 보낼 검사 글을 만든다. 제목·가격·설명을 앞에 두고 본문으로 채운다.
 * 제목·설명이 본문에 이미 들어 있으면(미리보기가 본문 앞부분인 경우가 많다) 한 번만 넣는다.
 */
export function buildListingText(parts: ListingParts): string {
  const title = clean(parts.title);
  const price = formatPrice(parts.price);
  const description = clean(parts.description);
  const body = clean(parts.body);
  const lines: string[] = [];
  if (title && !body.includes(title)) lines.push(title);
  if (price) lines.push(`가격 ${price}`);
  if (description && !body.includes(description)) lines.push(description);
  if (body) lines.push(body);
  return lines.join('\n').slice(0, MAX);
}

// 본문 영역 뒤쪽의 추천 상품·광고 묶음이 시작되는 제목들. 이 뒤의 글자(다른 판매자 상품, 광고 링크)는 검사에서 뺀다
const TAIL_MARKERS = ['이 상품과 비슷해요', '비슷한 새 상품', '새 상품은 어떠세요', '상점정보', '파워 링크', '함께 본 상품'];

/** 본문 글자에서 추천 상품·광고가 시작되는 곳 앞까지만 남긴다 */
export function cutTail(text: string): string {
  let end = text.length;
  for (const marker of TAIL_MARKERS) {
    const i = text.indexOf(marker);
    if (i >= 0 && i < end) end = i;
  }
  return text.slice(0, end);
}

type Json = Record<string, unknown>;

/** JSON-LD 글들에서 첫 schema.org Product를 찾아 이름·설명·가격을 꺼낸다. 형식이 깨졌으면 무시한다 */
export function productFromJsonLd(scripts: string[]): ListingParts | null {
  for (const raw of scripts) {
    let data: unknown;
    try {
      data = JSON.parse(raw);
    } catch {
      continue;
    }
    const nodes: unknown[] = Array.isArray(data) ? data : [data, ...(((data as Json)?.['@graph'] as unknown[]) ?? [])];
    for (const node of nodes) {
      const n = node as Json | null;
      const type = n?.['@type'];
      if (!n || !(type === 'Product' || (Array.isArray(type) && type.includes('Product')))) continue;
      const offers = (Array.isArray(n.offers) ? n.offers[0] : n.offers) as Json | undefined;
      const str = (v: unknown) => (typeof v === 'string' || typeof v === 'number' ? String(v) : null);
      return { title: str(n.name), description: str(n.description), price: str(offers?.price) };
    }
  }
  return null;
}

/** 화면에서 게시글 내용을 읽는다 (콘텐츠 스크립트에서만 부른다) */
export function readListing(doc: Document): string {
  const ld = [...doc.querySelectorAll('script[type="application/ld+json"]')].map((s) => s.textContent ?? '');
  const product = productFromJsonLd(ld);
  if (product && (product.title || product.description)) return buildListingText(product);
  // 상품 정보가 없으면 본문 영역 글자만 쓴다 (페이지 전체에는 메뉴·추천 상품이 섞인다)
  const main = doc.querySelector<HTMLElement>('article, main, [role="main"]');
  return buildListingText({ body: cutTail(main?.innerText ?? '').slice(0, MAX) });
}

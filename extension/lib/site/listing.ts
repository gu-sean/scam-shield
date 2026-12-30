/**
 * 중고거래 게시글 "이 거래 검사".
 *
 * 사이트마다 화면 구조(클래스 이름)는 자주 바뀌므로 그 구조에 기대지 않음. 게시글 주소 모양으로 글 화면인지만 알아보고,
 * 내용은 검색엔진용 상품 정보(schema.org Product JSON-LD: 이름·설명·가격)에서 읽음. 중고나라·당근은 이것을 넣음
 * 없으면(번개장터) 본문 영역 글자를 씀. og 메타 태그는 쓰지 않음: 번개장터는 모든 글에 사이트 소개 문구를 넣음
 */

import type { TextCheckResult } from '../api';
import { isUnchecked } from '../text/copy';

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
  // 실제 브라우저 시험(scripts/e2e.mjs)용. VITE_E2E=1로 빌드할 때만 들어감 (배포 빌드에는 없음)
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
 * 서버에 보낼 검사 글을 만듦. 제목·가격·설명을 앞에 두고 본문으로 채움
 * 제목·설명이 본문에 이미 들어 있으면(미리보기가 본문 앞부분인 경우가 많음) 한 번만 넣음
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

// 본문 영역 뒤쪽의 추천 상품·광고 묶음이 시작되는 제목들. 이 뒤의 글자(다른 판매자 상품, 광고 링크)는 검사에서 뺌
const TAIL_MARKERS = ['이 상품과 비슷해요', '비슷한 새 상품', '새 상품은 어떠세요', '상점정보', '파워 링크', '함께 본 상품'];

/** 본문 글자에서 추천 상품·광고가 시작되는 곳 앞까지만 남김 */
export function cutTail(text: string): string {
  let end = text.length;
  for (const marker of TAIL_MARKERS) {
    const i = text.indexOf(marker);
    if (i >= 0 && i < end) end = i;
  }
  return text.slice(0, end);
}

type Json = Record<string, unknown>;

/** JSON-LD 글들에서 첫 schema.org Product를 찾아 이름·설명·가격을 꺼냄. 형식이 깨졌으면 무시함 */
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

/** 번개장터 판매 글에만 있는 말. 목록이나 첫 화면에는 없음 */
const LISTING_WORDS = /구매하기|신고하기|상품상태/;

/**
 * 화면에서 게시글 내용을 읽음 (콘텐츠 스크립트에서만 부름)
 * sure가 false면 판매 글이 아닐 수 있음: 번개장터는 주소부터 바꾸고 한동안 앞 화면의 다른 상품들을 그대로 둠
 */
export function readListing(doc: Document): { text: string; sure: boolean } {
  const ld = [...doc.querySelectorAll('script[type="application/ld+json"]')].map((s) => s.textContent ?? '');
  const product = productFromJsonLd(ld);
  if (product && (product.title || product.description)) return { text: buildListingText(product), sure: true };
  // 상품 정보가 없으면 본문 영역 글자만 씀 (페이지 전체에는 메뉴·추천 상품이 섞임)
  const main = doc.querySelector<HTMLElement>('article, main, [role="main"]');
  const text = buildListingText({ body: cutTail(main?.innerText ?? '').slice(0, MAX) });
  return { text, sure: LISTING_WORDS.test(text) };
}

const MODEL_SIGNAL = '자체 AI 모델: 사기 문장과 비슷함';
/** 판매 글에는 맞지 않는 안내 (보낸 사람이 따로 없음) */
export const COMMON_ACTIONS = /^(보내기 전에 )?(원래|평소) (알던|쓰던)|^보낸 사람에게|^돈이나 개인정보를 보내지/;
const HOUSING_ACTION = '계약금';
const LISTING_ACTIONS = [
  '앱 안의 채팅과 안전결제로만 거래하세요',
  '다른 메신저로 부르거나 결제 링크를 보내면 거래를 멈추세요',
];

/**
 * 판매 글에 맞춘 결과. 가격·입금·택배 이야기가 늘 있는 글이라 메시지로 배운 AI 모델은 평범한 판매 글도 자주 의심함. 근거가 모델 하나뿐이면 경고도 안심도 하지 않고 확인할 점을 알려 줌
 */
export function forListing(r: TextCheckResult): TextCheckResult {
  const modelOnly =
    r.risk === 'caution' && !r.reported_identifier && r.signals.length > 0 && r.signals.every((s) => s === MODEL_SIGNAL);
  const first = r.actions[0] ?? '';
  // 모델만 의심한 글은 수법도 낱말로 짐작한 것이라, 집 계약 안내만 남기고 거래 안내로 바꿈
  const common = COMMON_ACTIONS.test(first) || (modelOnly && !first.startsWith(HOUSING_ACTION));
  const actions = !first || common ? LISTING_ACTIONS : r.actions;
  if (!modelOnly && !isUnchecked(r)) return { ...r, actions };
  return {
    ...r,
    risk: 'low',
    score: 0,
    unchecked: true,
    summary: '이 글만으로는 사기인지 알 수 없습니다. 돈을 보내기 전에 아래를 확인하세요.',
    signals: [],
    actions,
  };
}

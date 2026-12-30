import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { COMMON_ACTIONS, buildListingText, cutTail, forListing, formatPrice, listingSite, productFromJsonLd } from './listing';
import type { TextCheckResult } from '../api';
import { resultText } from '../text/copy';

describe('중고거래 게시글 알아보기', () => {
  it('게시글 화면에서만 버튼을 띄운다', () => {
    expect(listingSite('https://m.bunjang.co.kr/products/123456789')?.name).toBe('번개장터');
    expect(listingSite('https://web.joongna.com/product/987654')?.name).toBe('중고나라');
    expect(listingSite('https://www.daangn.com/kr/buy-sell/아이폰-abc123/')?.name).toBe('당근');
    expect(listingSite('https://m.bunjang.co.kr/search/products?q=아이폰')).toBeNull();
    expect(listingSite('https://www.daangn.com/kr/buy-sell/')).toBeNull(); // 목록 화면
    expect(listingSite('https://bunjang.co.kr.evil.com/products/1')).toBeNull();
    expect(listingSite('not a url')).toBeNull();
  });
});

describe('검사 글 만들기', () => {
  it('제목·가격·설명·본문을 합치고 겹치는 설명은 한 번만 넣는다', () => {
    const text = buildListingText({
      title: '아이폰 16 프로 미개봉',
      price: '600000',
      description: '급처합니다 택배만 가능',
      body: '급처합니다 택배만 가능\n입금하시면 바로 발송',
    });
    expect(text).toBe('아이폰 16 프로 미개봉\n가격 600,000원\n급처합니다 택배만 가능 입금하시면 바로 발송');
  });
  it('본문에 들어 있는 제목은 다시 넣지 않는다', () => {
    expect(buildListingText({ title: '자전거 팝니다', body: '자전거 팝니다 직거래만' })).toBe('자전거 팝니다 직거래만');
  });
  it('가격 형식을 맞추고 2,000자로 자른다', () => {
    expect(formatPrice('150,000원')).toBe('150,000원');
    expect(formatPrice('가격 문의')).toBe('');
    expect(formatPrice('9000.0')).toBe('9,000원'); // 당근 JSON-LD 가격 (소수점을 숫자로 붙이면 90,000원이 됨)
    expect(formatPrice(1550000 as unknown as string)).toBe('1,550,000원');
    expect(buildListingText({ body: '가'.repeat(3000) })).toHaveLength(2000);
  });
});

describe('상품 정보(JSON-LD) 읽기', () => {
  it('중고나라처럼 @graph 안에 있는 Product와 offers.price를 읽는다', () => {
    const ld = JSON.stringify({
      '@context': 'https://schema.org',
      '@graph': [{ '@type': 'Product', name: 'RTX 4080', description: '상태 좋습니다', offers: { price: 1550000 } }],
    });
    expect(productFromJsonLd([ld])).toEqual({ title: 'RTX 4080', description: '상태 좋습니다', price: '1550000' });
  });
  it('당근처럼 최상위 Product를 읽고, 다른 종류와 깨진 JSON은 건너뛴다', () => {
    const crumbs = JSON.stringify({ '@type': 'BreadcrumbList', itemListElement: [] });
    const product = JSON.stringify({ '@type': 'Product', name: '스커트', description: '겨울용' });
    expect(productFromJsonLd(['{깨짐', crumbs, product])?.title).toBe('스커트');
    expect(productFromJsonLd([crumbs])).toBeNull();
  });
});

describe('본문 뒤 추천 상품·광고 빼기', () => {
  it('번개장터처럼 본문 뒤에 붙은 추천 상품과 광고 링크를 자른다', () => {
    const page = '사인볼 판매합니다 직거래 가능 상점정보/후기 더보기 이 상품과 비슷해요 250,000원 파워 링크 AD https://청마부동산.com';
    expect(cutTail(page)).toBe('사인볼 판매합니다 직거래 가능 ');
    expect(cutTail('추천 없는 글')).toBe('추천 없는 글');
  });
});

describe('판매 글 결과', () => {
  const MODEL = '자체 AI 모델: 사기 문장과 비슷함';
  const got = (more: Partial<TextCheckResult>) =>
    forListing({
      risk: 'caution', score: 40, scam_type: null, summary: '맥락이 사기 수법과 비슷합니다', signals: [MODEL], similar_cases: [],
      actions: ['원래 알던 연락처로 보낸 사람에게 직접 물어보세요'], reported_identifier: false, llm_used: false, attribution: [],
      advisory_url: null, ...more,
    });
  it('AI 모델만 의심한 글은 경고도 안심도 하지 않는다', () => {
    const r = got({});
    expect(r).toMatchObject({ risk: 'low', unchecked: true, signals: [] });
    expect(resultText(r)).toContain('확인이 필요합니다');
    expect(resultText(r)).toContain('이 글만으로는');
    expect(resultText(r)).toContain('안전결제');
  });
  it('규칙·신고 이력·높은 위험은 그대로 경고한다', () => {
    expect(got({ signals: ['택배 거래만 고집', MODEL] }).risk).toBe('caution');
    expect(got({ reported_identifier: true }).risk).toBe('caution');
    expect(got({ risk: 'high', score: 80 }).risk).toBe('high');
    expect(got({ signals: ['AI 문맥 판정'] }).risk).toBe('caution');
  });
  it('서버가 보내는 AI 모델 문구와 같다', () => {
    expect(readFileSync('../backend/app/checks/text.py', 'utf-8')).toContain(`"MODEL_RISKY": "${MODEL}"`);
  });
  it('서버의 메시지용 기본 안내를 알아본다', () => {
    const server = readFileSync('../backend/app/checks/advice.py', 'utf-8');
    const fallback = /None: \["([^"]+)"\]/.exec(server)?.[1] ?? '';
    const impersonation = /OTHER_IMPERSONATION = \([^[]*\[\s*"([^"]+)"/.exec(server)?.[1] ?? '';
    expect(fallback).toMatch(COMMON_ACTIONS);
    expect(impersonation).toMatch(COMMON_ACTIONS);
  });
  it('주제에 맞는 안내는 바꾸지 않는다', () => {
    expect(got({ risk: 'low', score: 0, signals: [], actions: ['계약금은 소유자 계좌로'] }).actions).toEqual(['계약금은 소유자 계좌로']);
  });
});

describe('forListing 안내', () => {
  const base = { risk: 'caution', score: 50, scam_type: null, summary: '', signals: ['자체 AI 모델: 사기 문장과 비슷함'], similar_cases: [], reported_identifier: false, llm_used: false };
  const first = (actions: string[]) => forListing({ ...base, actions } as unknown as Parameters<typeof forListing>[0]).actions[0];
  it('메시지용 안내는 거래 안내로 바꾸고, 집 계약 안내는 남긴다', () => {
    expect(first(['돈이나 개인정보를 보내지 마세요. 공식 대표번호로 확인하세요'])).toContain('안전결제');
    expect(first(['원래 알던 연락처로 보낸 사람에게 직접 물어보세요'])).toContain('안전결제');
    expect(first(['보내기 전에 원래 알던 번호로 전화해 정말 그 사람이 부탁한 것인지 확인하세요'])).toContain('안전결제');
    expect(first(['수익을 장담하는 투자 권유는 사기이거나 불법입니다'])).toContain('안전결제');
    expect(first(['계약금·보증금은 소유자 계좌로만 보내세요'])).toContain('계약금');
  });
});

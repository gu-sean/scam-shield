import { describe, expect, it } from 'vitest';
import { DEFAULT_BRANDS } from './brands';
import { judgePage, type PageFacts, titleBrand } from './page';

const facts = (patch: Partial<PageFacts>): PageFacts => ({
  url: 'https://flower-shop.co.kr/wp-content/uploads/login.php',
  names: ['네이버 : 로그인'],
  hasPassword: true,
  formActions: [],
  shortInputs: 0,
  mentionsSecurityCard: false,
  linkHosts: [],
  ...patch,
});
const codes = (patch: Partial<PageFacts>) => judgePage(facts(patch), DEFAULT_BRANDS).map((s) => s.code);

describe('제목에서 브랜드 찾기', () => {
  it.each(['네이버 : 로그인', 'NAVER', '로그인 | 네이버', '네이버 로그인', 'KB국민은행 인터넷뱅킹', '카카오계정 - 로그인', '토스 로그인'])(
    '사칭할 만한 제목: %s',
    (title) => expect(titleBrand(title, DEFAULT_BRANDS)).not.toBeNull(),
  );

  it.each([
    '네이버 블로그 마케팅 | 로그인',
    '로그인 - 네이버웍스',
    '카카오톡 채널 상담 로그인',
    '쿠팡 파트너스 수익 후기',
    '토스',
    '당근',
    '로그인',
    '우리동네 꽃집',
    '네이버 | 우리동네 꽃집',
    '',
  ])('정상 제목: %s', (title) => expect(titleBrand(title, DEFAULT_BRANDS)).toBeNull());
});

describe('페이지 판정', () => {
  it('주소가 멀쩡한 사이트 안의 가짜 로그인 화면을 찾는다', () => {
    const [signal] = judgePage(facts({}), DEFAULT_BRANDS);
    expect(signal?.code).toBe('PAGE_BRAND_MISMATCH');
    expect(signal?.brand?.official_domains[0]).toBe('naver.com');
  });

  it('공식 화면을 베껴 링크가 공식 사이트로 남은 화면을 찾는다', () => {
    const copy = [...Array(12).fill('www.kbstar.com'), 'obank.kbstar.com', ...Array(6).fill('flower-shop.co.kr')];
    expect(codes({ names: ['로그인'], linkHosts: copy })).toEqual(['PAGE_COPIES_BRAND']);
    expect(codes({ names: ['로그인'], linkHosts: copy, hasPassword: false })).toEqual([]);
    expect(codes({ names: ['로그인'], linkHosts: copy, url: 'https://obank.kbstar.com/quics' })).toEqual([]);
  });

  it('간편 로그인·상담 링크 몇 개로는 걸리지 않는다', () => {
    const own = Array(20).fill('flower-shop.co.kr');
    expect(codes({ names: ['로그인'], linkHosts: [...own, ...Array(6).fill('nid.naver.com')] })).toEqual([]);
    expect(codes({ names: ['로그인'], linkHosts: ['accounts.kakao.com', 'pf.kakao.com'] })).toEqual([]);
  });

  it('비밀번호 칸이 없으면 보지 않는다', () => expect(codes({ hasPassword: false })).toEqual([]));

  it('공식 사이트·정부·대학·내부 주소는 보지 않는다', () => {
    for (const url of [
      'https://nid.naver.com/nidlogin.login',
      'https://www.example.go.kr/login',
      'https://portal.example.ac.kr/login',
      'http://192.168.0.1/login',
      'http://localhost:3000/login',
      'http://intranet/login',
    ])
      expect(codes({ url }), url).toEqual([]);
  });

  it('보조 신호는 강한 신호가 있을 때만 보탠다', () => {
    const weak = { url: 'https://shop.co.kr/oauth/kakao/login', formActions: ['https://sso.other.com/x'] };
    expect(codes({ ...weak, names: ['우리동네 꽃집'] })).toEqual([]);
    expect(codes(weak)).toEqual(['PAGE_BRAND_MISMATCH', 'FORM_POSTS_ELSEWHERE', 'BRAND_IN_PATH']);
  });

  it('같은 회사 주소로 보내는 폼은 신호가 아니다', () => {
    expect(codes({ formActions: ['https://login.flower-shop.co.kr/x', 'javascript:void(0)', ''] })).toEqual([
      'PAGE_BRAND_MISMATCH',
    ]);
  });

  it('보안카드 번호표를 통째로 묻는 화면만 잡는다', () => {
    const card = { names: ['본인 확인'], hasPassword: false, mentionsSecurityCard: true };
    expect(codes({ ...card, shortInputs: 35 })).toEqual(['ASKS_ALL_SECRETS']);
    expect(codes({ ...card, shortInputs: 2 })).toEqual([]); // 진짜 은행은 두 칸만 묻는다
    expect(codes({ ...card, shortInputs: 35, mentionsSecurityCard: false })).toEqual([]);
  });
});

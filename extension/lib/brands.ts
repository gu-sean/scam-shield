/** 사칭 대상 브랜드. 서버 /v1/brands 응답을 하루 한 번 받아 쓰고, 실패하면 이 기본값을 쓴다. */
export interface Brand {
  name: string;
  keywords: string[];
  official_domains: string[];
  /** false면 철자 변형을 보지 않는다 ('icloud' → 'cloud'처럼 흔한 낱말이 되는 키워드). 없으면 true */
  fuzzy?: boolean;
}

export const DEFAULT_BRANDS: Brand[] = [
  {
    name: '네이버',
    keywords: ['naver'],
    official_domains: ['naver.com', 'naver.me', 'navercorp.com', 'navercloudcorp.com'],
  },
  {
    name: '카카오',
    keywords: ['kakao'],
    official_domains: [
      'kakao.com',
      'kakaocorp.com',
      'kakaopay.com',
      'kakaobank.com',
      'kakaomobility.com',
      'kakaocloud.com',
      'kakaoenterprise.com',
      'kakaogames.com',
      'kakaoent.com',
      'kakaostyle.com',
      'kakaopaysec.com',
    ],
  },
  { name: '당근', keywords: ['daangn', 'karrot'], official_domains: ['daangn.com', 'karrotmarket.com'] },
  { name: '번개장터', keywords: ['bunjang'], official_domains: ['bunjang.co.kr'] },
  { name: '중고나라', keywords: ['joongna', 'joonggonara'], official_domains: ['joongna.com'] },
  {
    name: '토스',
    keywords: ['toss'],
    official_domains: ['toss.im', 'tossbank.com', 'tosspayments.com', 'tossinvest.com'],
  },
  { name: '쿠팡', keywords: ['coupang'], official_domains: ['coupang.com', 'coupangeats.com', 'coupangplay.com'] },
  { name: 'KB국민은행', keywords: ['kbstar'], official_domains: ['kbstar.com'] },
  {
    name: '신한',
    keywords: ['shinhan'],
    official_domains: ['shinhan.com', 'shinhancard.com', 'shinhansec.com', 'shinhanlife.co.kr'],
  },
  { name: '우리은행', keywords: ['wooribank'], official_domains: ['wooribank.com'] },
  { name: 'CJ대한통운', keywords: ['cjlogis'], official_domains: ['cjlogistics.com'] },
  { name: '우체국', keywords: ['epost'], official_domains: ['epost.go.kr', 'epostbank.go.kr'] },
  // 서버 backend/app/detection/brands.py와 같게 유지
  { name: '하나은행', keywords: ['hanabank'], official_domains: ['hanabank.com'] },
  // nhbank.com 첫 화면 og:title "NH농협은행"으로 확인함
  { name: 'NH농협', keywords: ['nonghyup', 'nhbank'], official_domains: ['nonghyup.com', 'nhbank.com'] },
  { name: 'KB국민카드', keywords: ['kbcard'], official_domains: ['kbcard.com'] },
  { name: '삼성카드', keywords: ['samsungcard'], official_domains: ['samsungcard.com'] },
  { name: '롯데글로벌로지스', keywords: ['lotteglogis'], official_domains: ['lotteglogis.com'] },
  { name: '한진택배', keywords: ['hanjin'], official_domains: ['hanjin.com', 'hanjin.co.kr', 'hanjinkal.co.kr'] },
  { name: '국민건강보험', keywords: ['nhis'], official_domains: ['nhis.or.kr'] },
  { name: '국세청 홈택스', keywords: ['hometax'], official_domains: ['hometax.go.kr'] },
  { name: '정부24', keywords: ['gov24'], official_domains: ['gov.kr'] },
  { name: 'BC카드', keywords: ['bccard'], official_domains: ['bccard.com'] },
  { name: '넷플릭스', keywords: ['netflix'], official_domains: ['netflix.com'] },
  { name: '애플', keywords: ['appleid', 'icloud'], official_domains: ['apple.com', 'icloud.com'], fuzzy: false },
  { name: '현대카드', keywords: ['hyundaicard'], official_domains: ['hyundaicard.com'] },
  { name: '롯데카드', keywords: ['lottecard'], official_domains: ['lottecard.co.kr'], fuzzy: false },
  { name: '로젠택배', keywords: ['ilogen'], official_domains: ['ilogen.com'], fuzzy: false },
  { name: '올리브영', keywords: ['oliveyoung'], official_domains: ['oliveyoung.co.kr'] },
  { name: 'LG U+', keywords: ['lguplus'], official_domains: ['lguplus.com'] },
  { name: 'SK텔레콤', keywords: ['sktelecom', 'tworld'], official_domains: ['sktelecom.com', 'tworld.co.kr'], fuzzy: false },
  { name: 'DHL', keywords: [], official_domains: ['dhl.com'], fuzzy: false },
];

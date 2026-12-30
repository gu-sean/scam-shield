/**
 * 이미 피해를 봤을 때 할 일 (help.html)
 * 절차와 번호의 근거: 은행연합회 소비자포털(지급정지·3영업일), 금융위원회 카드뉴스(1394·112, 본인계좌 일괄지급정지),
 * 경찰청 ECRM·피싱안심SOS, 중앙디지털성범죄피해자지원센터(d4u.stop.or.kr), 통신사기피해환급법 제2조(물품 거래 사기는 제외)
 */
import type { TextCheckResult } from '../api';

export type Situation = 'money' | 'trade' | 'info' | 'app' | 'threat';

export interface Step {
  title: string;
  text: string;
  /** 전화번호. 결과를 보는 곳이 컴퓨터라 누르는 대신 크게 보여 줌 */
  calls?: { number: string; name: string }[];
  links?: { name: string; url: string }[];
}

const POLICE = { number: '112', name: '경찰' };
const PHISHING = { number: '1394', name: '피싱 통합신고' };
const FSS = { number: '1332', name: '금융감독원' };
const KISA = { number: '118', name: '인터넷진흥원' };
const D4U = { number: '02-735-8994', name: '디지털성범죄피해자지원센터' };
const D4U_SITE = { name: '사진·영상 삭제 지원 (d4u.stop.or.kr)', url: 'https://d4u.stop.or.kr/' };
const ACCOUNTS = { name: '내 계좌 모두 보기 (payinfo.or.kr)', url: 'https://www.payinfo.or.kr/' };
const PHONES = { name: '내 명의 휴대폰 보기 (msafer.or.kr)', url: 'https://www.msafer.or.kr/' };
const EXPOSED = { name: '개인정보 노출 등록 (pd.fss.or.kr)', url: 'https://pd.fss.or.kr/' };
const ECRM = { name: '사이버범죄 신고 (ecrm.police.go.kr)', url: 'https://ecrm.police.go.kr/' };

const KEEP: Step = {
  title: '증거를 남기세요',
  text: '대화, 문자, 상대 계좌와 전화번호, 이체 내역을 캡처해 두세요. 대화방에서 나가거나 지우지 마세요.',
};

export const HELP: Record<Situation, { label: string; steps: Step[] }> = {
  money: {
    label: '돈을 보냈어요',
    steps: [
      {
        title: '지금 바로 지급정지를 요청하세요',
        text: '"사기로 송금했으니 지급정지해 주세요"라고 말하세요. 내 은행이나 돈을 받은 은행의 고객센터에 해도 됩니다. 은행 번호는 카드 뒷면이나 공식 앱에서 찾으세요.',
        calls: [POLICE, PHISHING],
      },
      KEEP,
      {
        title: '3영업일 안에 은행에 서류를 내세요',
        text: '전화로 신청했다면 피해구제신청서를 따로 내야 합니다. 필요한 서류는 은행에 물어보세요.',
      },
      {
        title: '다른 계좌도 확인하세요',
        text: '모르는 계좌가 있으면 그 은행에 바로 알리세요. 더 빠져나갈 것 같으면 은행에 "본인계좌 일괄지급정지"를 요청할 수 있습니다.',
        links: [ACCOUNTS],
      },
    ],
  },
  trade: {
    label: '중고거래에서 돈을 보냈어요',
    steps: [
      KEEP,
      {
        title: '경찰에 신고하세요',
        text: '인터넷으로 접수한 뒤 경찰서에 직접 가야 정식으로 접수됩니다.',
        calls: [POLICE],
        links: [ECRM],
      },
      {
        title: '은행에도 알리세요',
        text: '물건값을 보낸 사기는 보이스피싱과 달리 법에 따른 지급정지를 받지 못할 수 있습니다. 그래도 은행에 알리고 할 수 있는 조치를 물어보세요.',
      },
      {
        title: '거래한 앱에 신고하세요',
        text: '안전결제로 냈다면 구매 확정을 누르지 말고 고객센터에 알리세요.',
      },
    ],
  },
  info: {
    label: '비밀번호나 개인정보를 알려 줬어요',
    steps: [
      {
        title: '비밀번호를 바꾸세요',
        text: '받은 링크 말고 공식 앱이나 홈페이지에 직접 들어가 바꾸세요. 같은 비밀번호를 쓰는 다른 곳도 바꾸세요.',
      },
      {
        title: '카드·계좌 정보라면 바로 전화하세요',
        text: '카드 뒷면의 번호로 카드사나 은행에 전화해 정지와 재발급을 요청하세요. 돈이 빠져나갔다면 112에도 알리세요.',
      },
      {
        title: '신분증·주민등록번호라면 노출 사실을 등록하세요',
        text: '등록하면 내 이름으로 새 계좌나 카드를 만들기 어려워집니다.',
        calls: [FSS],
        links: [EXPOSED],
      },
      {
        title: '내 이름으로 만든 것이 있는지 보세요',
        text: '모르는 계좌나 휴대폰이 있으면 그 은행이나 통신사에 바로 알리세요.',
        links: [ACCOUNTS, PHONES],
      },
    ],
  },
  app: {
    label: '앱이나 파일을 설치했어요',
    steps: [
      {
        title: '그 휴대폰의 인터넷과 전화를 끊으세요',
        text: '비행기 모드를 켜고 와이파이도 끄세요. 그 휴대폰으로 은행 앱을 열거나 비밀번호를 넣지 마세요.',
      },
      {
        title: '다른 전화로 도움을 요청하세요',
        text: '악성 앱은 신고 전화를 가로챌 수 있습니다. 가족이나 주변 사람의 전화를 쓰세요. 돈이 빠져나갔다면 112에 먼저 전화하세요.',
        calls: [KISA, POLICE],
      },
      {
        title: '앱을 지우고 점검받으세요',
        text: '휴대폰 서비스센터에서 점검받고, 초기화해야 하는지 물어보세요.',
      },
      {
        title: '안전한 기기에서 비밀번호를 바꾸세요',
        text: '휴대폰에 있던 인증서는 버리고 다시 발급받으세요. 모르는 계좌나 휴대폰이 있는지도 확인하세요.',
        links: [ACCOUNTS, PHONES],
      },
    ],
  },
  threat: {
    label: '협박을 받고 있어요',
    steps: [
      {
        title: '돈을 보내지 말고 답장하지 마세요',
        text: '한 번 보내면 더 요구하는 경우가 많습니다. 이미 보냈다면 112에 전화해 지급정지도 함께 요청하세요.',
      },
      KEEP,
      {
        title: '경찰에 신고하세요',
        text: '지금 위험하다고 느끼면 바로 112에 전화하세요. 급하지 않으면 인터넷으로도 접수할 수 있습니다.',
        calls: [POLICE],
        links: [ECRM],
      },
      {
        title: '사진이나 영상으로 협박한다면 상담받으세요',
        text: '퍼진 사진·영상의 삭제를 돕는 공공기관입니다. 평일은 오전 8시~오후 10시, 주말과 공휴일은 오전 9시~오후 6시에 전화를 받습니다.',
        calls: [D4U],
        links: [D4U_SITE],
      },
    ],
  },
};

export const SITUATIONS = Object.keys(HELP) as Situation[];
export const isSituation = (s: unknown): s is Situation => typeof s === 'string' && s in HELP;

/** 글 검사 결과에 맞는 대처 화면. 중고거래는 지급정지가 안 될 수 있고, 가짜 링크는 비밀번호를 바꾸는 것이 먼저 */
export function helpFor(r: Pick<TextCheckResult, 'scam_type' | 'summary' | 'signals'>): Situation {
  // 가족을 해치겠다는 전화는 돈을 보낸 뒤의 지급정지가 먼저
  if (/^가족을|투자|^대출을|^거짓말로 돈/.test(r.summary)) return 'money';
  if (/협박/.test(r.summary)) return 'threat';
  if (r.scam_type === 'secondhand') return 'trade';
  if (r.signals.some((s) => /앱 설치 유도|앱을 설치하라고|원격|\.apk/.test(s))) return 'app';
  if (r.scam_type === 'phishing' || /^통장이나 카드|계정을 빼앗/.test(r.summary)) return 'info';
  return 'money';
}

/** 파일: 앱을 설치하는 파일일 때만 앱 안내. 가짜 로그인 문서나 프로그램은 비밀번호부터 바꿔야 함 */
export const helpForFile = (reasons: { code: string }[]): Situation =>
  reasons.some((r) => /^APK_|^ARCHIVE_APK$/.test(r.code)) ? 'app' : 'info';

export const HELP_LABEL = '이미 돈이나 정보를 보냈어요';
export const helpLabel = (s: Situation) => (s === 'app' ? '이미 앱을 설치했어요' : HELP_LABEL);
export const helpPath = (s: Situation) => `/help.html#${s}` as const;

/** 팝업, 확장 화면, 페이지 위 창이 함께 쓰는 문구 */
import type { Risk } from './api';

export const RISK_LABEL: Record<Risk, string> = { high: '위험도 높음', caution: '주의 필요', low: '특이사항 없음' };

/** 검사 기록의 시각: 하루 안은 "3분 전", 그 뒤는 날짜 */
export function timeAgo(at: number, now = Date.now()): string {
  const min = Math.floor((now - at) / 60_000);
  if (min < 1) return '방금';
  if (min < 60) return `${min}분 전`;
  if (min < 24 * 60) return `${Math.floor(min / 60)}시간 전`;
  return new Date(at).toLocaleDateString('ko-KR', { month: 'short', day: 'numeric' });
}

/** 할 일 제목. '특이사항 없음'에 "이렇게 하세요"는 뭔가 해야 하는 것처럼 읽힘 */
export const actionsHeading = (risk: Risk, unchecked = false) => (risk === 'low' && !unchecked ? '그래도 의심되면' : '이렇게 하세요');
export const pointsHeading = (risk: Risk) => (risk === 'low' ? '참고한 점' : '이렇게 판단한 이유');

export const scoreLabel = (score: number) => `위험 점수 100점 중 ${score}점`;
/** 경고한 결과에만 점수 표시: '특이사항 없음'의 0점은 안전 보장으로 읽힘 */
export const showsScore = (risk: Risk) => risk !== 'low';

/** 검사하지 못했을 때 오류 다음 줄에 붙임. "다시 시도하세요"만으로는 급한 송금 요구를 받은 사람이 그대로 보낼 수 있음 */
const UNTIL_CHECKED = {
  text: '결과를 볼 때까지 돈을 보내거나 링크를 누르지 마세요.',
  link: '결과를 볼 때까지 이 링크를 열지 마세요.',
  file: '결과를 볼 때까지 이 파일을 열지 마세요.',
};
export const notChecked = (error: string, what: keyof typeof UNTIL_CHECKED): string => `${error}\n${UNTIL_CHECKED[what]}`;

export const AUTO_NOTE = '자동 판단이라 틀리거나 놓칠 수 있습니다.';
export const LLM_NOTE = 'AI가 문맥을 함께 판단했습니다.';

/** 규칙만으로는 가를 수 없는 글: 색과 제목으로 안심시키지 않음. */
export const UNCHECKED_LABEL = '확인이 필요합니다';
export const UNCHECKED_SUMMARY =
  '돈·정보·앱 설치 요구나 낯선 링크가 있습니다. 이 글만으로는 사기인지 알 수 없으니, 보낸 사람이 맞는지 먼저 확인하세요.';
export const isUnchecked = (r: { unchecked?: boolean; risk: Risk; summary: string }): boolean =>
  r.risk === 'low' && (r.unchecked ?? r.summary.includes('정밀 판정이 필요'));
/** 서버의 문구는 화면용으로 바꾸고, 판매 글(lib/listing.ts forListing)처럼 따로 정한 문구는 그대로 씀 */
export const uncheckedSummary = (summary?: string): string =>
  summary && !summary.includes('정밀 판정이 필요') ? summary : UNCHECKED_SUMMARY;

/** 가족이나 지인에게 붙여넣어 알릴 글. 검사한 글은 넣지 않음 (개인정보가 있을 수 있음) */
export function resultText(r: { risk: Risk; score: number; summary?: string; actions: string[]; unchecked?: boolean }): string {
  const unchecked = isUnchecked({ ...r, summary: r.summary ?? '' });
  const summary = unchecked ? uncheckedSummary(r.summary) : r.summary;
  return [
    `[Scam Shield 검사 결과] ${unchecked ? UNCHECKED_LABEL : `${RISK_LABEL[r.risk]}${showsScore(r.risk) ? ` (${r.score}/100)` : ''}`}`,
    ...(summary ? [summary] : []),
    ...(r.actions.length ? ['', actionsHeading(r.risk, unchecked), ...r.actions.map((a, i) => (r.actions.length > 1 ? `${i + 1}. ${a}` : a))] : []),
    '',
    AUTO_NOTE,
  ].join('\n');
}
export const COPY_LABEL = '결과 복사';
export const COPIED = '복사했습니다. 채팅에 붙여넣으세요';
export const COPY_FAILED = '복사하지 못했습니다';

export const FEEDBACK_LABEL = {
  false_positive: '판정이 틀렸어요',
  false_negative: '사기 같아요',
} as const;
export const LINK_FEEDBACK_LABEL = { false_negative: '사기 링크 같아요', false_positive: '경고가 틀렸어요' } as const;
export const REPORT_SITE_LABEL = '사기 사이트 같아요';
export const REPORT_IDENTIFIER_LABEL = '이 번호·계좌를 사기로 신고';
export const REPORT_IDENTIFIER_NOTE = '번호 그대로가 아니라 바꾼 값(해시)만 보내고, 여러 사람이 신고해야 다른 검사에 반영됩니다.';
export const REPORTED_IDENTIFIER_NOTE = '사기 신고 이력이 있는 계좌·전화번호가 들어 있습니다.';

/** 신고 결과를 버튼에 보여줄 문구 */
export function reportStatus(reply: { ok: true; data: boolean } | { ok: false; error: string } | undefined): string {
  if (!reply) return '신고를 보내지 못했습니다. 다시 누르세요';
  if (!reply.ok) return reply.error;
  return reply.data ? '신고했습니다. 고맙습니다' : '이미 신고한 내용입니다';
}

/** 팝업, 확장 화면, 페이지 위 창이 함께 쓰는 문구 */
import type { Risk } from '../api';

/** 판정 머리의 색. none: 판단하지 못함, official: 공식 주소 */
export type Tone = Risk | 'none' | 'official';

export const RISK_LABEL: Record<Risk, string> = { high: '사기가 의심됩니다', caution: '조심하세요', low: '의심할 점을 못 찾았습니다' };
export const FILE_LABEL: Record<Risk, string> = { high: '위험한 파일 같습니다', caution: '이 파일을 조심하세요', low: RISK_LABEL.low };
/** 기록 목록의 짧은 판정 */
export const RISK_SHORT: Record<Risk, string> = { high: '사기 의심', caution: '조심', low: '의심할 점 없음' };
export const UNCHECKED_SHORT = '확인 필요';

/** 검사 기록의 시각: 하루 안은 "3분 전", 그 뒤는 날짜 */
export function timeAgo(at: number, now = Date.now()): string {
  const min = Math.floor((now - at) / 60_000);
  if (min < 1) return '방금';
  if (min < 60) return `${min}분 전`;
  if (min < 24 * 60) return `${Math.floor(min / 60)}시간 전`;
  return new Date(at).toLocaleDateString('ko-KR', { month: 'short', day: 'numeric' });
}

/**
 * 줄이 어색하게 끊기지 않게 붙임. 화면에 보여 줄 때만 쓰고, 복사하는 글에는 쓰지 않음
 * "(naver.com) / 이 아닙니다"의 괄호와 조사, "이 / 글만으로는"의 한 글자 낱말과 다음 말, "볼 / 수 있습니다"
 */
export const glue = (text: string) =>
  text
    .replace(/\)(?=[가-힣])/g, ')\u2060')
    .replace(/ 수 (?=[있없])/g, '\u00a0수\u00a0')
    .replace(/(^|\s)([이그안못]) (?=[가-힣])/g, '$1$2\u00a0');

/** 할 일 한 줄을 '할 행동'과 까닭으로 나눔: 행동만 굵게 먼저 보여 주어, 까닭을 다 읽지 않아도 무엇을 할지 알게 함 */
export function splitAction(action: string): { lead: string; rest: string } {
  const parts = action.split(/(?<=[가-힣]\.)\s+/);
  const lead = Math.max(0, parts.findIndex((p) => /세요\.?$/.test(p)));
  return { lead: parts[lead]!.replace(/\.$/, ''), rest: parts.filter((_, i) => i !== lead).join(' ') };
}

/** 할 일 제목. 의심할 점이 없는데 "이렇게 하세요"는 뭔가 해야 하는 것처럼 읽힘 */
export const actionsHeading = (risk: Risk, unchecked = false) => (risk === 'low' && !unchecked ? '그래도 의심되면' : '지금 이렇게 하세요');
export const pointsHeading = (risk: Risk) => (risk === 'low' ? '참고한 점' : '왜 이렇게 봤나요?');

export const scoreLabel = (score: number) => `위험 점수 100점 중 ${score}점`;
/** 경고한 결과에만 점수 표시: 의심할 점이 없을 때의 0점은 안전 보장으로 읽힘 */
export const showsScore = (risk: Risk) => risk !== 'low';

/** 검사하지 못했을 때 오류 다음 줄에 붙임. "다시 시도하세요"만으로는 급한 송금 요구를 받은 사람이 그대로 보낼 수 있음 */
const UNTIL_CHECKED = {
  text: '결과를 볼 때까지 돈을 보내거나 링크를 누르지 마세요.\n급하면 1394(피싱 통합신고)에 물어보세요.',
  link: '결과를 볼 때까지 이 링크를 열지 마세요.',
  file: '결과를 볼 때까지 이 파일을 열지 마세요.',
};
export const notChecked = (error: string, what: keyof typeof UNTIL_CHECKED): string => `${error}\n${UNTIL_CHECKED[what]}`;

export const AUTO_NOTE = '자동 판단이라 틀리거나 놓칠 수 있습니다.';
/** 긴 글의 결과에 붙임. 검사하지 않은 곳까지 괜찮다고 읽히지 않게 */
export const CUT_NOTE = '글이 길어 앞부분과 끝부분만 검사했습니다. 가운데가 의심되면 그 부분만 따로 검사하세요.';
/** 가짜를 경고한 자리에서 진짜로 가는 버튼 */
export const openReal = (brand?: string) => (brand ? `진짜 ${brand} 열기` : '공식 사이트 열기');
export const llmFailed = (why: string) => `내 AI 키로 판단하지 못했습니다: ${why}`;
export const LLM_NOTE = 'AI가 문맥을 함께 판단했습니다.';

/** 규칙만으로는 가를 수 없는 글: 색과 제목으로 안심시키지 않음. */
export const UNCHECKED_LABEL = '확인이 필요합니다';
export const UNCHECKED_SUMMARY =
  '돈·정보·앱 설치 요구나 낯선 링크가 있습니다. 이 글만으로는 사기인지 알 수 없으니, 보낸 사람이 맞는지 먼저 확인하세요.';
export const isUnchecked = (r: { unchecked?: boolean; risk: Risk; summary: string }): boolean =>
  r.risk === 'low' && (r.unchecked ?? r.summary.includes('정밀 판정이 필요'));
/** 서버의 문구는 화면용으로 바꾸고, 판매 글(lib/site/listing.ts forListing)처럼 따로 정한 문구는 그대로 씀 */
export const uncheckedSummary = (summary?: string): string =>
  summary && !summary.includes('정밀 판정이 필요') ? summary : UNCHECKED_SUMMARY;

/** 가족이나 지인에게 붙여넣어 알릴 글. 검사한 글은 넣지 않음 (개인정보가 있을 수 있음) */
export function resultText(r: { risk: Risk; score: number; summary?: string; actions: string[]; unchecked?: boolean; label?: string }): string {
  const unchecked = isUnchecked({ ...r, summary: r.summary ?? '' });
  const summary = unchecked ? uncheckedSummary(r.summary) : r.summary;
  return [
    `[Scam Shield 검사 결과] ${unchecked ? UNCHECKED_LABEL : `${r.label ?? RISK_LABEL[r.risk]}${showsScore(r.risk) ? ` (위험 점수 ${r.score}/100)` : ''}`}`,
    ...(summary ? [summary] : []),
    ...(r.actions.length ? ['', actionsHeading(r.risk, unchecked), ...r.actions.map((a, i) => (r.actions.length > 1 ? `${i + 1}. ${a}` : a))] : []),
    '',
    AUTO_NOTE,
  ].join('\n');
}
export const COPY_LABEL = '결과 복사';
export const COPIED = '복사했습니다. 채팅에 붙여넣으세요';
export const COPY_FAILED = '복사하지 못했습니다. 다시 누르세요';

export const FEEDBACK_LABEL = {
  false_positive: '잘못된 경고예요',
  false_negative: '사기 같아요',
} as const;
export const LINK_FEEDBACK_LABEL = { false_negative: '사기 링크 같아요', false_positive: '잘못된 경고예요' } as const;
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

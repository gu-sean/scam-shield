// 배너와 팝업이 함께 쓰는 문구

export const RISK_LABEL = { high: '위험도 높음', caution: '주의 필요', low: '특이사항 없음' } as const;

/** 검사 기록의 시각: 하루 안이면 "3분 전"처럼, 그보다 오래면 날짜로 */
export function timeAgo(at: number, now = Date.now()): string {
  const min = Math.floor((now - at) / 60_000);
  if (min < 1) return '방금';
  if (min < 60) return `${min}분 전`;
  if (min < 24 * 60) return `${Math.floor(min / 60)}시간 전`;
  return new Date(at).toLocaleDateString('ko-KR', { month: 'short', day: 'numeric' });
}

// AI 판단은 틀릴 수 있다는 점을 함께 알린다
/** '특이사항 없음'에 "이렇게 하세요"라고 하면 뭔가 해야 하는 것처럼 읽힌다 */
export function actionsHeading(risk: 'low' | 'caution' | 'high'): string {
  return risk === 'low' ? '그래도 의심되면' : '이렇게 하세요';
}

export const LLM_NOTE = 'AI가 문맥을 함께 판단했습니다. AI도 틀릴 수 있으니 의심되면 직접 확인하세요.';

export const FEEDBACK_LABEL = {
  false_positive: '사기가 아니에요 (판정 틀림)',
  false_negative: '사기 같아요 (놓친 것 신고)',
} as const;
export const REPORT_IDENTIFIER_LABEL = '메시지 속 번호·계좌를 사기로 신고';
export const REPORT_IDENTIFIER_NOTE = '번호는 해시로만 보내며, 여러 사람이 신고해야 다른 사용자 검사에 반영됩니다.';

/** 신고 결과를 버튼에 보여줄 문구로 바꾼다 */
export function reportStatus(reply: { ok: true; data: boolean } | { ok: false; error: string } | undefined): string {
  if (!reply) return '신고를 보내지 못했습니다';
  if (!reply.ok) return reply.error;
  return reply.data ? '신고했어요. 고맙습니다' : '이미 신고한 내용입니다';
}

export const REPORTED_IDENTIFIER_NOTE = '메시지 속 계좌·전화번호가 사기 신고 이력과 일치합니다.';

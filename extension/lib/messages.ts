/** 콘텐츠 스크립트·팝업 ↔ 백그라운드 메시지 형식 */
import type { LocalSignal } from './domain';
import type { FeedbackKind, TextCheckResult, UrlCheckResult } from './api';
import type { Identifier } from './mask';

export type Message =
  | { type: 'check-url'; url: string; localSignals: LocalSignal['code'][] }
  | { type: 'check-text'; text: string }
  | { type: 'show-text-result'; outcome: TextCheckOutcome }
  | { type: 'send-feedback'; kind: FeedbackKind; target: 'url' | 'text'; input: string }
  | { type: 'report-identifiers'; identifiers: Identifier[] }
  | { type: 'show-error'; message: string };

export type Reply<T> = { ok: true; data: T } | { ok: false; error: string };

export type CheckUrlReply = Reply<UrlCheckResult>;
/** 텍스트 검사 결과와, 신고할 때 쓸 마스킹한 본문·번호 해시 (원문은 들고 다니지 않는다) */
export interface TextCheckOutcome {
  result: TextCheckResult;
  masked: string;
  identifiers: Identifier[];
}

export type CheckTextReply = Reply<TextCheckOutcome>;
export type ReportReply = Reply<boolean>;

/** 콘텐츠 스크립트·팝업 ↔ 백그라운드 메시지 형식 */
import type { LocalSignal } from './site/domain';
import type { FeedbackKind, FileCheckResult, Risk, TextCheckResult, UrlCheckResult } from './api';
import type { FileFacts } from './media/file';
import type { Situation } from './text/help';
import type { LinkOutcome, TextLink } from './site/link';
import type { Identifier } from './text/mask';

export type Message =
  | { type: 'check-url'; url: string; localSignals: LocalSignal['code'][] }
  /** keep: 팝업이 도중에 닫혀도 결과를 남겨 둠 (lib/kept.ts) */
  /** listing: 중고거래 판매 글 (lib/site/listing.ts forListing) */
  | { type: 'check-text'; text: string; keep?: boolean; listing?: boolean }
  /** 들어가지 않고 주소만 검사함. keep: 팝업에 붙여넣은 글 (위와 같음) */
  | { type: 'check-link'; url: string; keep?: string }
  /** 이름은 이 브라우저의 검사 기록에만 씀. 서버로는 facts만 보냄 */
  | { type: 'check-file'; name: string; facts: FileFacts }
  /** 이 페이지의 위험도. 검사하지 않았으면 null (lib/site/site.ts) */
  | { type: 'ping' }
  /** 이 탭의 방패 아이콘 표시. low면 지움 */
  | { type: 'mark-tab'; risk: Risk }
  /** 닫은 사이트 경고를 다시 띄움 */
  | { type: 'show-warning' }
  /** 우클릭 검사의 답을 기다리는 동안 */
  | { type: 'show-busy'; link?: boolean }
  /** 링크 우클릭 검사의 결과 */
  | { type: 'show-link-result'; outcome: LinkOutcome }
  /** 페이지 위 창에서 '이미 돈이나 정보를 보냈어요'를 눌렀을 때. 콘텐츠 스크립트는 확장 화면을 직접 열 수 없음 */
  | { type: 'open-help'; situation: Situation }
  | { type: 'show-text-result'; outcome: TextCheckOutcome }
  | { type: 'send-feedback'; kind: FeedbackKind; target: 'url' | 'text'; input: string }
  | { type: 'report-identifiers'; identifiers: Identifier[] }
  /** again: '다시 검사'를 누르면 보낼 메시지 */
  | { type: 'show-error'; message: string; again: Recheck };

export type Recheck = { type: 'check-text'; text: string } | { type: 'check-link'; url: string };

export type Reply<T> = { ok: true; data: T } | { ok: false; error: string };

export type CheckUrlReply = Reply<UrlCheckResult>;
export type CheckLinkReply = Reply<LinkOutcome>;
/** 텍스트 검사 결과와, 신고할 때 쓸 마스킹한 본문·번호 해시 (원문은 들고 다니지 않음) */
export interface TextCheckOutcome {
  result: TextCheckResult;
  /** 내 AI 키로 정밀 판정을 하려다 실패한 까닭 (한도 초과·키 오류). 판정은 규칙 결과 그대로 */
  llmError?: string;
  masked: string;
  /** 글이 길어 가운데는 검사하지 못했는지 */
  cut?: boolean;
  /** 글 속 링크가 실제로 가는 곳 */
  links: TextLink[];
  identifiers: Identifier[];
}

export type CheckTextReply = Reply<TextCheckOutcome>;
export type CheckFileReply = Reply<FileCheckResult>;
export type ReportReply = Reply<boolean>;

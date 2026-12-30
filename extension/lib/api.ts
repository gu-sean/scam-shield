/** 분석 API 클라이언트. 백그라운드 서비스 워커에서만 호출함 (host_permissions로 CORS 우회) */
import type { Brand } from './site/brands';
import type { FileFacts } from './media/file';
import type { ClientVerdict, LlmRequest } from './text/llm';

export const API_BASE: string = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000';

export type Risk = 'low' | 'caution' | 'high';

export interface UrlCheckResult {
  risk: Risk;
  score: number;
  reasons: { code: string; message: string }[];
  official_url: string | null;
  /** Safe Browsing 결과일 때만 채워짐. 경고에 출처와 링크를 반드시 표시해야 함. */
  attribution: string[];
  advisory_url: string | null;
  learn_more_url: string | null;
  cached: boolean;
}

export interface BlocklistPrefixes {
  prefix_hex_len: number;
  count: number;
  generated_at: string;
  prefixes: string[];
}

export type ScamType = 'phishing' | 'impersonation' | 'secondhand';

/** 서버가 찾은 비슷한 실제 사례 (정책브리핑 보도자료, 공공누리 제1유형) */
export interface SimilarCase {
  title: string;
  source: string;
  url: string;
  similarity: number;
  scam_type: ScamType;
  excerpt: string;
}

export interface TextCheckResult {
  risk: Risk;
  score: number;
  scam_type: 'phishing' | 'impersonation' | 'secondhand' | null;
  summary: string;
  signals: string[];
  similar_cases: SimilarCase[];
  actions: string[];
  reported_identifier: boolean;
  llm_used: boolean;
  /** 돈·정보·앱 설치 요구나 낯선 링크가 있는데 AI 판정을 받지 못함. */
  unchecked?: boolean;
  attribution: string[];
  advisory_url: string | null;
  /** 규칙만으로 가르기 어려운 메시지. 사용자 키가 있으면 이 질문을 LLM에 묻고 답을 다시 보냄 */
  llm_request?: LlmRequest | null;
}

export interface FileCheckResult {
  risk: Risk;
  score: number;
  summary: string;
  reasons: { code: string; message: string }[];
  actions: string[];
  /** 알려진 악성 파일 목록과 비교했는지 */
  hash_checked: boolean;
}

export type FeedbackKind = 'false_positive' | 'false_negative';

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** 서버가 멈췄을 때 기다리는 시간. 사이트 검사는 지나면 로컬 규칙만으로 경고함 */
const WAIT_MS = 20_000;
const URL_WAIT_MS = 10_000;

/** 화면에 보여 줄 오류 문구: 까닭과 할 일 */
export function errorMessage(err: unknown, online = navigator.onLine): string {
  if (err instanceof ApiError) {
    if (err.status < 500 && err.message) return err.message; // 한도 초과는 1분인지 하루인지 서버가 알려 줌
    if (err.status === 429) return '한꺼번에 너무 많이 검사했습니다. 1분 뒤에 다시 시도하세요.';
    return '검사 서버에 문제가 생겼습니다. 잠시 후 다시 시도하세요.';
  }
  if (!online) return '인터넷에 연결되어 있지 않습니다. 연결을 확인하고 다시 시도하세요.';
  if (err instanceof DOMException && err.name === 'TimeoutError')
    return '검사 서버의 답이 너무 늦습니다. 잠시 후 다시 시도하세요.';
  return '검사 서버에 연결하지 못했습니다. 잠시 후 다시 시도하세요.';
}

async function request<T>(path: string, installId: string, body?: unknown, waitMs = WAIT_MS): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Install-Id': installId },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(waitMs),
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({}));
    throw new ApiError(res.status, typeof detail?.detail === 'string' ? detail.detail : '');
  }
  return res.json() as Promise<T>;
}

export const api = {
  brands: (installId: string) => request<Brand[]>('/v1/brands', installId),
  blocklistPrefixes: (installId: string) => request<BlocklistPrefixes>('/v1/blocklist/prefixes', installId),
  checkUrl: (installId: string, url: string, localSignals: string[]) =>
    request<UrlCheckResult>('/v1/check/url', installId, { url, local_signals: localSignals }, URL_WAIT_MS),
  checkText: (installId: string, text: string, identifierHashes: string[], hiddenAddress = false, llmVerdict?: ClientVerdict) =>
    request<TextCheckResult>('/v1/check/text', installId, {
      text,
      identifier_hashes: identifierHashes,
      ...(hiddenAddress ? { hidden_address: true } : {}),
      ...(llmVerdict ? { llm_verdict: llmVerdict } : {}),
    }),
  checkFile: (installId: string, facts: FileFacts) => request<FileCheckResult>('/v1/check/file', installId, facts),
  feedback: (installId: string, kind: FeedbackKind, target: 'url' | 'text', input: string) =>
    request<{ received: boolean }>('/v1/feedback', installId, { kind, target, input }),
  reportIdentifier: (installId: string, kind: 'phone' | 'account', valueHash: string) =>
    request<{ received: boolean }>('/v1/report/identifier', installId, { kind, value_hash: valueHash }),
};

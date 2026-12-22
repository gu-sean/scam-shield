/**
 * 사용자 자신의 LLM 키로 하는 정밀 판정. 서버는 규칙으로 가르기 어려운 메시지일 때 질문(llm_request)만 돌려주고,
 * 백그라운드가 이 질문을 사용자가 고른 곳(Gemini·Groq)에 직접 묻는다. 키는 이 기기의 storage.local에만 있고
 * 우리 서버로는 보내지 않는다. 묻는 글은 서버와 같은 마스킹한 본문이다.
 */
import { browser } from 'wxt/browser';

export type LlmProvider = 'gemini' | 'groq';

export interface LlmConfig {
  provider: LlmProvider;
  apiKey: string;
  model: string;
}

export interface LlmRequest {
  system: string;
  prompt: string;
  schema: Record<string, unknown>;
}

export interface ClientVerdict {
  verdict: 'scam' | 'normal' | 'unsure';
  reason: string;
}

interface ProviderInfo {
  name: string;
  label: string;
  origin: string;
  defaultModel: string;
  keyUrl: string;
  keyHint: string;
}

export const PROVIDERS: Record<LlmProvider, ProviderInfo> = {
  gemini: {
    name: 'Gemini',
    label: 'Google Gemini (무료 등급)',
    origin: 'https://generativelanguage.googleapis.com/*',
    defaultModel: 'gemini-3.5-flash-lite',
    keyUrl: 'https://aistudio.google.com/apikey',
    keyHint: 'Google AI Studio에서 무료로 만들 수 있습니다',
  },
  groq: {
    name: 'Groq',
    label: 'Groq (무료 등급)',
    origin: 'https://api.groq.com/*',
    defaultModel: 'openai/gpt-oss-20b',
    keyUrl: 'https://console.groq.com/keys',
    keyHint: 'Groq 콘솔에서 무료로 만들 수 있습니다',
  },
};

const TIMEOUT_MS = 12_000;

export async function getLlmConfig(): Promise<LlmConfig | null> {
  const { llmConfig } = await browser.storage.local.get('llmConfig');
  const c = llmConfig as Partial<LlmConfig> | undefined;
  if (!c?.apiKey || !c.provider || !(c.provider in PROVIDERS)) return null;
  return {
    provider: c.provider,
    apiKey: c.apiKey,
    model: c.model || PROVIDERS[c.provider].defaultModel,
  };
}

export async function saveLlmConfig(config: LlmConfig | null): Promise<void> {
  if (config) await browser.storage.local.set({ llmConfig: config });
  else await browser.storage.local.remove('llmConfig');
}

/** 모델이 ```json …```으로 감싸거나 앞뒤에 말을 붙여도 첫 {부터 마지막 }까지만 읽는다. 형식이 틀리면 unsure. */
export function parseVerdict(raw: unknown): ClientVerdict {
  if (typeof raw !== 'string') return { verdict: 'unsure', reason: '' };
  const start = raw.indexOf('{');
  const end = raw.lastIndexOf('}');
  try {
    const data = JSON.parse(start >= 0 && end > start ? raw.slice(start, end + 1) : raw) as Record<string, unknown>;
    const verdict = data.verdict === 'scam' || data.verdict === 'normal' ? data.verdict : 'unsure';
    return {
      verdict,
      reason: String(data.reason ?? '')
        .trim()
        .slice(0, 120),
    };
  } catch {
    return { verdict: 'unsure', reason: '' };
  }
}

/** Gemini responseSchema는 OpenAPI 부분집합이다: 대문자 type, additionalProperties 없음 (서버 app/llm.py와 같음) */
export function geminiSchema(schema: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {
    type: String(schema.type).toUpperCase(),
  };
  if (schema.enum) out.enum = schema.enum;
  if (schema.properties) {
    out.properties = Object.fromEntries(
      Object.entries(schema.properties as Record<string, Record<string, unknown>>).map(([k, v]) => [
        k,
        geminiSchema(v),
      ]),
    );
    out.required = schema.required;
  }
  return out;
}

export class LlmError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function post(url: string, headers: Record<string, string>, body: unknown): Promise<unknown> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...headers },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!res.ok) throw new LlmError(res.status, llmErrorMessage(res.status));
  return res.json();
}

export function llmErrorMessage(status: number): string {
  if (status === 400 || status === 401 || status === 403) return '키가 맞지 않거나 이 모델을 쓸 수 없습니다.';
  if (status === 404) return '모델 이름을 찾을 수 없습니다.';
  if (status === 429) return '무료 사용 한도를 넘었습니다. 잠시 뒤 다시 시도하세요.';
  return `AI 서비스가 응답하지 않습니다 (HTTP ${status}).`;
}

export async function askLlm(config: LlmConfig, req: LlmRequest): Promise<ClientVerdict> {
  if (config.provider === 'gemini') {
    const url = `https://generativelanguage.googleapis.com/v1beta/models/${encodeURIComponent(config.model)}:generateContent`;
    const data = (await post(
      url,
      { 'x-goog-api-key': config.apiKey },
      {
        systemInstruction: { parts: [{ text: req.system }] },
        contents: [{ role: 'user', parts: [{ text: req.prompt }] }],
        generationConfig: {
          temperature: 0,
          responseMimeType: 'application/json',
          responseSchema: geminiSchema(req.schema),
        },
      },
    )) as { candidates?: { content?: { parts?: { text?: string }[] } }[] };
    return parseVerdict(data.candidates?.[0]?.content?.parts?.[0]?.text);
  }
  const data = (await post(
    'https://api.groq.com/openai/v1/chat/completions',
    { Authorization: `Bearer ${config.apiKey}` },
    {
      model: config.model,
      temperature: 0,
      messages: [
        { role: 'system', content: req.system },
        { role: 'user', content: req.prompt },
      ],
      response_format: { type: 'json_object' },
    },
  )) as { choices?: { message?: { content?: string } }[] };
  return parseVerdict(data.choices?.[0]?.message?.content);
}

/** 연결 시험용 짧은 질문. 키·모델이 맞으면 형식에 맞는 판정이 돌아온다. */
export const TEST_REQUEST: LlmRequest = {
  system:
    '메시지가 사기인지 판정해 verdict(scam·normal·unsure), scam_type, reason(한국어 한 문장)을 JSON으로 답하세요.',
  prompt: '<message>\n내일 회의는 3시에 2층 회의실에서 해요\n</message>\n\n이 메시지를 판정해 JSON으로 답하세요.',
  schema: {
    type: 'object',
    properties: {
      verdict: { type: 'string', enum: ['scam', 'normal', 'unsure'] },
      scam_type: {
        type: 'string',
        enum: ['phishing', 'impersonation', 'secondhand', 'none'],
      },
      reason: { type: 'string' },
    },
    required: ['verdict', 'scam_type', 'reason'],
  },
};

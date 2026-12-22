import { afterEach, describe, expect, it, vi } from 'vitest';
import { askLlm, geminiSchema, LlmError, parseVerdict, TEST_REQUEST } from './llm';

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number, body: unknown) {
  const fetch = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal('fetch', fetch);
  return fetch;
}

describe('LLM 답 읽기', () => {
  it('JSON 판정을 읽는다', () => {
    expect(parseVerdict('{"verdict":"scam","scam_type":"impersonation","reason":"가족 사칭"}')).toEqual({
      verdict: 'scam',
      reason: '가족 사칭',
    });
  });

  it('```json으로 감싸거나 말을 붙여도 읽는다', () => {
    expect(parseVerdict('결과입니다\n```json\n{"verdict":"normal","reason":"일상 대화"}\n```').verdict).toBe('normal');
  });

  it('형식이 틀리거나 모르는 값이면 unsure', () => {
    expect(parseVerdict('잘 모르겠어요').verdict).toBe('unsure');
    expect(parseVerdict('{"verdict":"maybe"}').verdict).toBe('unsure');
    expect(parseVerdict(undefined).verdict).toBe('unsure');
  });

  it('이유는 120자까지만', () => {
    expect(parseVerdict(JSON.stringify({ verdict: 'scam', reason: '가'.repeat(300) })).reason).toHaveLength(120);
  });
});

describe('Gemini 형식', () => {
  it('type을 대문자로, additionalProperties는 뺀다', () => {
    const out = geminiSchema({
      type: 'object',
      properties: { verdict: { type: 'string', enum: ['scam'] } },
      required: ['verdict'],
      additionalProperties: false,
    });
    expect(out).toEqual({
      type: 'OBJECT',
      properties: { verdict: { type: 'STRING', enum: ['scam'] } },
      required: ['verdict'],
    });
  });
});

describe('사용자 키로 묻기', () => {
  it('Gemini: 키는 헤더로, 판정을 돌려준다', async () => {
    const fetch = stubFetch(200, { candidates: [{ content: { parts: [{ text: '{"verdict":"normal","reason":"회의 안내"}' }] } }] });
    const v = await askLlm({ provider: 'gemini', apiKey: 'k-123', model: 'm' }, TEST_REQUEST);
    expect(v.verdict).toBe('normal');
    const [url, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain('/models/m:generateContent');
    expect(url).not.toContain('k-123');
    expect((init.headers as Record<string, string>)['x-goog-api-key']).toBe('k-123');
  });

  it('Groq: OpenAI 형식', async () => {
    const fetch = stubFetch(200, { choices: [{ message: { content: '{"verdict":"scam","reason":"돈 요구"}' } }] });
    const v = await askLlm({ provider: 'groq', apiKey: 'g-1', model: 'x' }, TEST_REQUEST);
    expect(v).toEqual({ verdict: 'scam', reason: '돈 요구' });
    const [, init] = fetch.mock.calls[0] as unknown as [string, RequestInit];
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer g-1');
  });

  it('한도 초과는 알기 쉬운 문구로', async () => {
    stubFetch(429, {});
    await expect(askLlm({ provider: 'gemini', apiKey: 'k', model: 'm' }, TEST_REQUEST)).rejects.toThrowError(LlmError);
    await expect(askLlm({ provider: 'gemini', apiKey: 'k', model: 'm' }, TEST_REQUEST)).rejects.toThrow(/한도/);
  });
});

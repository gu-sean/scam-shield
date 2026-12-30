import { afterEach, describe, expect, it, vi } from 'vitest';
import { api, ApiError, errorMessage } from './api';

afterEach(() => vi.unstubAllGlobals());

describe('errorMessage', () => {
  it('서버 오류 번호를 그대로 보여 주지 않는다', () => {
    expect(errorMessage(new ApiError(500, 'Internal Server Error'), true)).toContain('서버에 문제');
    expect(errorMessage(new ApiError(404, ''), true)).toContain('서버에 문제');
    expect(errorMessage(new ApiError(429, ''), true)).toContain('1분 뒤');
    expect(errorMessage(new ApiError(429, '내일 다시 시도하세요.'), true)).toBe('내일 다시 시도하세요.');
    expect(errorMessage(new ApiError(400, '글이 비어 있습니다'), true)).toBe('글이 비어 있습니다');
  });
  it('인터넷 끊김, 늦은 답, 연결 실패를 구별한다', () => {
    expect(errorMessage(new TypeError('Failed to fetch'), false)).toContain('인터넷');
    expect(errorMessage(new DOMException('', 'TimeoutError'), true)).toContain('늦습니다');
    expect(errorMessage(new TypeError('Failed to fetch'), true)).toContain('연결하지 못했습니다');
  });
});

it('답이 없는 서버를 끝없이 기다리지 않는다', async () => {
  const timeout = vi.spyOn(AbortSignal, 'timeout').mockImplementation(() => AbortSignal.abort(new DOMException('', 'TimeoutError')));
  vi.stubGlobal('fetch', (_: string, init: RequestInit) =>
    init.signal?.aborted ? Promise.reject(init.signal.reason) : new Promise(() => {}),
  );
  await expect(api.checkUrl('id', 'https://a.test', [])).rejects.toHaveProperty('name', 'TimeoutError');
  expect(timeout).toHaveBeenCalledWith(10_000);
  timeout.mockRestore();
});

import { describe, expect, it } from 'vitest';
import { reportStatus } from './copy';
import { extractIdentifiers, fitText, hashIdentifiers, MAX_TEXT, maskForServer, maskText } from './mask';

describe('extractIdentifiers', () => {
  it('번호와 계좌를 종류별로 뽑고, 숫자만 남겨 서버와 같은 해시를 만든다', async () => {
    const ids = await extractIdentifiers('010-9876-5432로 연락하고 110-123-456789 계좌로 보내 01098765432');
    expect(ids).toEqual([
      { kind: 'phone', hash: 'e42cc5618f17206e389dca0b3b89187e110577b4190f8148bd83641f85a159a6' },
      { kind: 'account', hash: '3f9e91c3b729e9b556915016a158d59853fa11d3dd681dba77da42b52a9f924a' },
    ]);
    expect(await hashIdentifiers('010 9876 5432')).toEqual(['e42cc5618f17206e389dca0b3b89187e110577b4190f8148bd83641f85a159a6']);
  });

  it('마스킹한 본문에는 번호가 남지 않는다', async () => {
    expect(await extractIdentifiers(maskText('010-9876-5432로 연락'))).toEqual([]);
  });

  it('점으로 구분한 번호도 가리고 같은 해시를 만든다', async () => {
    expect(maskText('010.9876.5432로 연락')).toBe('010-****-5432로 연락');
    expect(maskText('카드 1234.5678.9012.3456')).toBe('카드 ******');
    expect(await hashIdentifiers('010.9876.5432')).toEqual(await hashIdentifiers('010-9876-5432'));
  });

  it('전각 숫자나 보이지 않는 문자로 쪼갠 번호도 가린다', async () => {
    expect(maskText('０１０-９８７６-５４３２로 연락')).toBe('010-****-5432로 연락');
    const zw = String.fromCharCode(0x200b);
    expect(maskText(`010-98${zw}76-5432`)).toBe('010-****-5432');
    expect(await hashIdentifiers('０１０-９８７６-５４３２')).toEqual(await hashIdentifiers('010-9876-5432'));
  });
});

describe('fitText', () => {
  it('짧으면 그대로, 길면 끝부분을 줄 단위로 남긴다', () => {
    expect(fitText('  안녕  ')).toBe('안녕');
    const chat = Array.from({ length: 300 }, (_, i) => `[상대] ${i}번째 메시지입니다`).join('\n');
    const fit = fitText(chat);
    expect(fit.length).toBeLessThanOrEqual(MAX_TEXT);
    expect(fit.startsWith('[상대]')).toBe(true);
    expect(fit.endsWith('299번째 메시지입니다')).toBe(true);
    // 줄바꿈이 없는 긴 글은 끝 2000자를 그대로 쓴다
    expect(fitText('가'.repeat(3000))).toHaveLength(MAX_TEXT);
  });
});

describe('reportStatus', () => {
  it('신고 응답을 버튼 문구로 바꾼다', () => {
    expect(reportStatus({ ok: true, data: true })).toContain('신고했어요');
    expect(reportStatus({ ok: true, data: false })).toContain('이미');
    expect(reportStatus({ ok: false, error: '요청이 너무 많습니다' })).toBe('요청이 너무 많습니다');
    expect(reportStatus(undefined)).toContain('보내지 못했');
  });
});

describe('maskForServer', () => {
  it('keeps the newest words when masking pushes the text past the limit', () => {
    const text = `${'가'.repeat(MAX_TEXT - 17)} 계좌 12-34-56 마지막말`;
    expect(text.length).toBeLessThanOrEqual(MAX_TEXT);
    expect(maskText(text).length).toBeGreaterThan(MAX_TEXT);
    const out = maskForServer(text);
    expect(out.length).toBeLessThanOrEqual(MAX_TEXT);
    expect(out.endsWith('마지막말')).toBe(true);
  });

  it('leaves short text as masked', () => {
    expect(maskForServer('안녕하세요')).toBe(maskText('안녕하세요'));
  });
});

describe('maskText and links with @', () => {
  it('keeps the domain-before-@ trick inside a link, still masks real emails', () => {
    expect(maskText('확인 https://www.naver.com@evil-login.top/x')).toContain('www.naver.com@evil-login.top');
    expect(maskText('문의는 help@naver.com 으로')).toBe('문의는 h***@naver.com 으로');
  });
});

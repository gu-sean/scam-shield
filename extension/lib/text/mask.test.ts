import { describe, expect, it } from 'vitest';
import { extractIdentifiers, hashIdentifiers, hiddenAddress, MAX_CHECK, MAX_TEXT, maskForServer, maskText, splitText } from './mask';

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

describe('splitText', () => {
  it('짧으면 하나, 길면 세 조각까지. 한도 안에서는 빠지는 글자가 없다', () => {
    expect(splitText('  ')).toEqual([]);
    expect(splitText(' 안녕 ')).toEqual(['안녕']);
    for (const n of [2001, 3000, 3899, 3901, 4500, MAX_CHECK]) {
      const text = Array.from({ length: n }, (_, i) => String.fromCharCode(0xac00 + i)).join('');
      const parts = splitText(text);
      expect(parts.length).toBeLessThanOrEqual(3);
      expect(parts.every((p) => p.length <= MAX_TEXT)).toBe(true);
      expect(new Set(parts.join('')).size).toBe(n);
    }
  });
  it('아주 길면 처음과 마지막을 남긴다', () => {
    const text = `처음${'가'.repeat(MAX_CHECK * 2)}마지막`;
    const parts = splitText(text);
    expect(parts).toHaveLength(3);
    expect(parts[0]!.startsWith('처음')).toBe(true);
    expect(parts[2]!.endsWith('마지막')).toBe(true);
  });
  it('이모지를 반으로 가르지 않는다 (반쪽이 섞이면 서버가 읽지 못한다)', () => {
    for (let pad = 0; pad < 4; pad++) {
      const parts = splitText(`${'가'.repeat(pad)}${'😀'.repeat(4000)}`);
      expect(parts.every((p) => p.length > 1900 && p.isWellFormed())).toBe(true);
      expect(maskForServer(`${'😀'.repeat(1500)}${'가'.repeat(pad)}`).isWellFormed()).toBe(true);
    }
  });
  it('경계에 걸린 번호도 가려진 채로 나뉜다', () => {
    for (let pad = 1985; pad <= 2000; pad++) {
      const parts = splitText(maskText(`${'가'.repeat(pad)}010-9876-5432${'나'.repeat(3000)}`));
      expect(parts.join(' ')).not.toContain('9876');
    }
  });
});

describe('hiddenAddress', () => {
  it('글자를 바꿔 적은 주소를 알아본다 (서버 hidden_address와 같다)', () => {
    for (const t of ['달려요 ⓐkko②.com', 'Tⓕ-12.COM', 'play7.ⓒⓞⓜ', '𝐛𝐞𝐭88.com']) expect(hiddenAddress(t), t).toBe(true);
  });
  it('줄 번호·기호는 아니다', () => {
    for (const t of ['①naver.com ②daum.net', '① 가입 ② 로그인 www.gov.kr', 'ⓒ 2026 example.com', '버전 ②.3']) expect(hiddenAddress(t), t).toBe(false);
  });
  it('줄 번호가 붙은 주소는 띄어 놓는다', () => expect(maskText('①naver.com')).toBe('1 naver.com'));
});

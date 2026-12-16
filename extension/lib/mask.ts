/**
 * 개인정보 마스킹 (E-05). 서버로 보내기 전에 반드시 거친다.
 * backend/app/detection/masking.py 와 같은 규칙이다.
 * 한국어는 숫자 바로 뒤에 조사가 붙으므로(010-1234-5678로) \b 대신 숫자 경계 전후 탐색을 쓴다.
 */

const ND = '(?<!\\d)';
const NA = '(?!\\d)';

const RRN = new RegExp(`${ND}\\d{6}-?[1-4]\\d{6}${NA}`, 'g');
// 구분자로 '-', 공백, '.'을 모두 받는다 (010.1234.5678처럼 점으로 쓰는 경우도 많다)
const CARD = new RegExp(`${ND}(?:\\d{4}[- .]?){3}\\d{4}${NA}`, 'g');
const PHONE = new RegExp(`${ND}(01[016789])[- .]?(\\d{3,4})[- .]?(\\d{4})${NA}`, 'g');
const ACCOUNT = new RegExp(`${ND}(?:\\d{2,6}-\\d{2,6}-\\d{2,8}(?:-\\d{1,3})?|\\d{11,14})${NA}`, 'g');
// 주소 안("://" 뒤)의 '@'는 메일이 아니라 꾸민 링크일 수 있다(https://www.naver.com@evil.top): 가리지 않는다
const EMAIL = /(?<![\w.%+/-])([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g;

// 전각 숫자(０１０)와 보이지 않는 문자(zero-width)로 번호를 쪼개면 위 정규식이 놓친다.
// 서버의 clean_text(backend/app/detection/text_rules.py)와 같은 정리를 먼저 한다.
const INVISIBLE = /[\u00ad\u200b-\u200f\u2060\ufeff]/g;

export function cleanText(text: string): string {
  return text.normalize('NFKC').replace(INVISIBLE, '');
}

export function maskText(text: string): string {
  return cleanText(text)
    .replace(RRN, '******')
    .replace(CARD, '******')
    .replace(PHONE, (_m, prefix: string, _mid: string, last: string) => `${prefix}-****-${last}`)
    .replace(ACCOUNT, (m) => `${m.slice(0, 3)}******`)
    .replace(EMAIL, (_m, first: string, domain: string) => `${first}***@${domain}`);
}

export type IdentifierKind = 'phone' | 'account';

export interface Identifier {
  kind: IdentifierKind;
  /** 숫자만 남긴 SHA-256 (서버의 hash_identifier와 같은 방식) */
  hash: string;
}

async function sha256Hex(value: string): Promise<string> {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(value));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

/** 원문에서 계좌·전화번호를 뽑아 종류와 해시만 남긴다. 휴대폰 번호와 겹치는 숫자는 번호로 본다. */
export async function extractIdentifiers(text: string): Promise<Identifier[]> {
  const found = new Map<string, IdentifierKind>();
  for (const [kind, re] of [
    ['phone', PHONE],
    ['account', ACCOUNT],
  ] as const) {
    for (const m of cleanText(text).matchAll(re)) {
      const digits = m[0].replace(/\D/g, '');
      if (!found.has(digits)) found.set(digits, kind);
    }
  }
  const ids: Identifier[] = [];
  for (const [digits, kind] of found) ids.push({ kind, hash: await sha256Hex(digits) });
  return ids.slice(0, 10);
}

/** 검사 요청에 붙이는 해시 목록 */
export async function hashIdentifiers(text: string): Promise<string[]> {
  return (await extractIdentifiers(text)).map((i) => i.hash);
}

/** 서버가 받는 최대 글자 수 (backend max_text_length) */
export const MAX_TEXT = 2000;

/**
 * 길면 끝부분을 검사한다. 붙여 넣은 대화는 돈·링크 요구 같은 최근 말이 끝에 있다.
 * 줄 중간에서 자르지 않도록, 앞쪽 4분의 1 안에 줄바꿈이 있으면 그 다음 줄부터 쓴다.
 */
export function fitText(raw: string, max = MAX_TEXT): string {
  const text = raw.trim();
  if (text.length <= max) return text;
  const tail = text.slice(-max);
  const nl = tail.indexOf('\n');
  return (nl >= 0 && nl < max / 4 ? tail.slice(nl + 1) : tail).trim();
}

/** 가린 뒤 다시 서버 한도에 맞춘다. 가리면 글자 수가 조금 늘 수 있어서(짧은 계좌번호), 최근 말이 있는 끝은 두고 앞을 자른다. */
export function maskForServer(text: string, max = MAX_TEXT): string {
  const masked = maskText(text);
  return masked.length <= max ? masked : masked.slice(-max);
}

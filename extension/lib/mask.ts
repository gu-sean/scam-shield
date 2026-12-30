/**
 * 개인정보 마스킹. 서버로 보내기 전에 반드시 거침
 * backend/app/detection/masking.py 와 같은 규칙임
 * 한국어는 숫자 바로 뒤에 조사가 붙으므로(010-1234-5678로) \b 대신 숫자 경계 전후 탐색을 씀
 */

const ND = '(?<!\\d)';
const NA = '(?!\\d)';

const RRN = new RegExp(`${ND}\\d{6}-?[1-4]\\d{6}${NA}`, 'g');
// 구분자로 '-', 공백, '.'을 모두 받음 (010.1234.5678처럼 점으로 쓰는 경우도 많음)
const CARD = new RegExp(`${ND}(?:\\d{4}[- .]?){3}\\d{4}${NA}`, 'g');
const PHONE = new RegExp(`${ND}(01[016789])[- .]?(\\d{3,4})[- .]?(\\d{4})${NA}`, 'g');
const ACCOUNT = new RegExp(`${ND}(?:\\d{2,6}-\\d{2,6}-\\d{2,8}(?:-\\d{1,3})?|\\d{11,14})${NA}`, 'g');
// 주소 안("://" 뒤)의 '@'는 메일이 아니라 꾸민 링크일 수 있다(https://www.naver.com@evil.top): 가리지 않음
const EMAIL = /(?<![\w.%+/-])([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})/g;

// 전각 숫자(０１０)와 보이지 않는 문자(zero-width)로 번호를 쪼개면 위 정규식이 놓침
// 서버의 clean_text(backend/app/detection/text_rules.py)와 같은 정리를 먼저 함
const INVISIBLE = /[\u00ad\u200b-\u200f\u2060\ufeff]/g;

// 글자를 바꿔 적은 주소: "ⓐkko②.com". cleanText가 보통 글자로 바꾸면 흔적이 사라지므로 먼저 보고 서버에 따로 알림
// backend/app/detection/masking.py hidden_address와 같음
const ODD = '\\u2460-\\u24ff\\u2776-\\u2793\\u{1f130}-\\u{1f189}\\u{1d400}-\\u{1d7ff}';
const ODD_HOST = new RegExp(`(?<![a-z0-9*\\-.${ODD}])(?:[a-z0-9*\\-${ODD}]{1,63}\\.){1,5}([a-z${ODD}]{2,8})(?![a-z0-9])`, 'giu');
const ODD_CHAR = new RegExp(`[${ODD}]`, 'u');
const ODD_TLD = new Set('com net org kr co io me cc to xyz top shop site info online link click live vip club biz'.split(' '));

export function hiddenAddress(text: string): boolean {
  for (const m of text.matchAll(ODD_HOST)) {
    const host = m[0].replace(/^[\u2460-\u249b\u2776-\u2793]+/, ''); // "①naver.com"은 줄 번호가 붙은 것
    if (ODD_CHAR.test(host) && ODD_TLD.has(m[1]!.normalize('NFKC').toLowerCase())) return true;
  }
  return false;
}

// 줄 번호가 붙은 주소("①naver.com"). 그대로 바꾸면 "1naver.com"이 되어 네이버를 흉내 낸 주소로 보임
const NUMBERED = /(?<!\S)([\u2460-\u249b\u2776-\u2793])(?=[a-z])/gi;

export function cleanText(text: string): string {
  return text.replace(NUMBERED, '$1 ').normalize('NFKC').replace(INVISIBLE, '');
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

/** 원문에서 계좌·전화번호를 뽑아 종류와 해시만 남김. 휴대폰 번호와 겹치는 숫자는 번호로 봄. */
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
  return ids.slice(-10); // 서버 한도. 넘치면 최근 말에 나온 번호를 남김
}

/** 검사 요청에 붙이는 해시 목록 */
export async function hashIdentifiers(text: string): Promise<string[]> {
  return (await extractIdentifiers(text)).map((i) => i.hash);
}

/** 서버가 받는 최대 글자 수 (backend max_text_length) */
export const MAX_TEXT = 2000;

/** 조각끼리 겹치는 글자 수. 경계에 걸린 문장도 한 조각에는 온전히 들어감 */
const OVERLAP = 100;
/** 한 번에 검사하는 글자 수 (세 조각). 더 길면 가운데를 빼고 앞부분과 끝부분을 봄 */
export const MAX_CHECK = MAX_TEXT * 3 - OVERLAP * 2;
export const TOO_LONG_NOTE = '글이 길어 앞부분과 끝부분만 검사합니다.';

/** 글자 수로 자르면 이모지가 반으로 갈림. 양 끝에 남은 반쪽을 뗌 */
export function wholeChars(cut: string): string {
  return cut.replace(/^[\uDC00-\uDFFF]/, '').replace(/[\uD800-\uDBFF]$/, '');
}

/**
 * 긴 글을 서버 한도에 맞춰 세 조각까지 나눔. 끝만 보면 뒤에 긴 안내문을 붙인 사기 메일을 놓침
 * 번호를 가린 글을 넣음: 먼저 나누면 중간에서 잘린 번호가 가려지지 않음
 */
export function splitText(masked: string): string[] {
  const text = masked.trim();
  if (text.length <= MAX_TEXT) return text ? [text] : [];
  const parts = [text.slice(0, MAX_TEXT), text.slice(-MAX_TEXT)];
  if (text.length > MAX_TEXT * 2 - OVERLAP) {
    const end = text.length - MAX_TEXT + OVERLAP;
    parts.splice(1, 0, text.slice(end - MAX_TEXT, end));
  }
  return parts.map(wholeChars);
}

/** 가린 뒤 다시 서버 한도에 맞춤. 가리면 글자 수가 조금 늘 수 있어서(짧은 계좌번호), 최근 말이 있는 끝은 두고 앞을 자름. */
export function maskForServer(text: string, max = MAX_TEXT): string {
  const masked = maskText(text);
  return masked.length <= max ? masked : wholeChars(masked.slice(-max));
}

/** 링크 검사(우클릭, 팝업에 붙여넣은 링크, 사진 속 QR)의 결과 문구. 아직 들어가기 전임 */
import type { Risk, UrlCheckResult } from '../api';
import type { Brand } from './brands';
import { AUTO_NOTE, type Tone } from '../text/copy';
import { analyzeUrl, extractHost, isOfficial, type LocalSignal } from './domain';
import { cleanText } from '../text/mask';
import { qrUrl } from '../media/ocr-text';

/** 누구나 아무 주소로 만들 수 있는 단축 주소. 서버의 PUBLIC_SHORTENERS와 같게 (backend/app/detection/domain.py) */
const SHORTENERS = new Set([
  'naver.me', 'me2.do', 'kko.to', 'bit.ly', 'han.gl', 'url.kr', 'vo.la', 'buly.kr', 't.co', 'tinyurl.com', 'is.gd',
  'ow.ly', 'goo.gl', 'c11.kr', 'shorturl.at', 'rb.gy', 'cutt.ly', 'tiny.cc', 'lrl.kr', 'zrr.kr',
]);

export interface LinkText {
  tone: Tone;
  title: string;
  summary: string;
}

// 글에서 주소를 찾는 규칙. 서버의 URL_PATTERN과 같게 (backend/app/detection/text_rules.py)
const TLDS =
  'com|net|org|kr|co|io|me|im|ly|gl|cc|to|do|ws|us|xyz|top|shop|site|info|online|help|link|click|live|life|app|dev|' +
  'store|club|vip|biz|pro|asia|cn|ru|buzz|sbs|cfd|icu|fun|work|win|bond|rest|lat|page|today|services|support|' +
  'money|cash|loan|finance|delivery|express|space|website|tech|news|best|mobi|center|gift';
const TAIL = '[^\\s<>"\'()\\[\\]가-힣ㄱ-ㅎㅏ-ㅣ]';
const LOOKALIKE = '\\u0370-\\u03ff\\u0400-\\u04ff';
const URLS = new RegExp(
  `(?:https?://|www\\.)${TAIL}+` +
    `|(?<![a-z0-9.@-])shorturl\\.at/${TAIL}+` +
    `|(?<![a-z0-9.@${LOOKALIKE}-])[a-z0-9${LOOKALIKE}-]+(?:\\.[a-z0-9${LOOKALIKE}-]+)*\\.(?:${TLDS})(?![a-z0-9-])(?:/${TAIL}*)?` +
    `|(?<![\\p{L}\\p{N}_.@-])[가-힣]{2,}\\.(?:${TLDS})/${TAIL}+`,
  'giu',
);

/** 글 속 링크 하나가 실제로 가리키는 사이트 */
export interface TextLink {
  host: string;
  kind: 'fake' | 'short' | 'unknown' | 'official';
  /** 그렇게 본 까닭 */
  note?: string;
}

export const LINK_KIND: Record<TextLink['kind'], string> = {
  fake: '의심 주소',
  short: '단축 주소',
  unknown: '낯선 주소',
  official: '공식 주소',
};

// 눌리지 않게 점을 바꿔 쓴 주소: naevr[.]com
const DEFANG = /\s?(?:\[\.\]|\(\.\)|\{\.\}|\[dot\]|\(dot\)|。)\s?/gi;

/** 공식 사이트를 거쳐 다른 곳으로 보내는 링크(link.naver.com/?url=https://evil.top) 안의 주소 */
function redirectTargets(url: string): string[] {
  try {
    const { searchParams } = new URL(url.includes('://') ? url : `http://${url}`);
    return [...searchParams.values()].map((v) => (/^https?%3a/i.test(v) ? decodeURIComponent(v) : v)).filter((v) => /^https?:\/\//i.test(v));
  } catch {
    return [];
  }
}

/** 글 속 링크가 가는 곳. 조심할 것부터, 같은 사이트는 한 번만. 서버에 묻지 않음 */
export function linksInText(text: string, brands: Brand[]): TextLink[] {
  const found = new Map<string, TextLink>();
  const urls = [...cleanText(text).replace(DEFANG, '.').matchAll(URLS)].map(([match]) => match.replace(/[.,)]+$/, ''));
  for (const url of urls.flatMap((u) => [u, ...redirectTargets(u)])) {
    const host = extractHost(url);
    if (!host || found.has(host)) continue;
    const signal = analyzeUrl(url, brands)[0];
    if (signal) found.set(host, { host, kind: 'fake', note: signal.message });
    else if (SHORTENERS.has(host)) found.set(host, { host, kind: 'short', note: '들어가기 전에는 어디로 가는지 알 수 없습니다' });
    else found.set(host, { host, kind: brands.some((b) => isOfficial(host, b)) ? 'official' : 'unknown' });
  }
  const order = Object.keys(LINK_KIND);
  return [...found.values()].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
}

/** 결과 창에 보여 줄 만큼만 */
export const MAX_TEXT_LINKS = 3;

/** 화면에 보여 줄 링크 검사 결과 */
export interface LinkOutcome {
  url: string;
  text: LinkText;
  result: UrlCheckResult;
  /** 공식 주소가 있을 때 그 회사 이름 */
  brand?: string;
}

/** 가족·지인에게 알릴 글. 채팅에서 눌리는 링크가 되지 않게 사이트 이름만, 점을 [.]로 바꿔 적음 */
export function linkCopyText({ url, text, result }: LinkOutcome): string {
  const reasons = result.risk === 'low' ? [] : result.reasons.map((r) => `- ${r.message}`);
  return [`[Scam Shield] ${text.title}`, `주소: ${extractHost(url).replaceAll('.', '[.]')}`, text.summary, ...reasons, AUTO_NOTE].join('\n');
}

/** 붙여넣은 것이 링크 하나뿐이면 그 주소. 다른 말이 섞여 있으면 null: 글 검사가 그 안의 링크도 함께 봄 */
export function onlyLink(text: string): string | null {
  const word = text.trim();
  return word === '' || /\s/.test(word) ? null : qrUrl(word);
}

export function linkText(url: string, risk: Risk, brands: Brand[]): LinkText {
  const host = extractHost(url);
  if (risk === 'high') return { tone: risk, title: '위험한 링크 같습니다', summary: '이 링크에 들어가지 마세요.' };
  if (risk === 'caution')
    return { tone: risk, title: '이 링크를 조심하세요', summary: '들어가지 말고, 필요하면 공식 앱이나 검색으로 직접 찾아가세요.' };
  // naver.me는 네이버가 운영하지만 어디로든 보낼 수 있으므로 공식 주소보다 먼저 봄
  if (SHORTENERS.has(host))
    return { tone: 'none', title: '어디로 가는지 알 수 없습니다', summary: '짧게 줄인 주소라 진짜 주소가 보이지 않습니다. 모르는 사람이 보냈다면 들어가지 마세요.' };
  const official = brands.find((b) => isOfficial(host, b));
  if (official)
    return { tone: 'official', title: `${official.name} 공식 주소입니다`, summary: '주소만 확인했습니다. 다른 사람이 올린 글의 내용까지 믿을 수 있다는 뜻은 아닙니다.' };
  return { tone: 'low', title: '경고할 점을 못 찾았습니다', summary: '안전을 보장하지는 않습니다. 비밀번호나 카드번호를 묻는다면 주소를 다시 확인하세요.' };
}

/** 서버에 묻지 못했을 때: 확장의 규칙에 걸린 링크는 '주의'로 알림. 걸린 것이 없으면 null (안전하다고 말하지 않음) */
export function localLinkResult(local: LocalSignal[]): UrlCheckResult | null {
  if (local.length === 0) return null;
  const official = local.find((s) => s.official)?.official;
  return {
    risk: 'caution',
    score: 0,
    reasons: local.map((s) => ({ code: s.code, message: s.message })),
    official_url: official ? `https://${official}` : null,
    attribution: [],
    advisory_url: null,
    learn_more_url: null,
    cached: false,
  };
}

/** 팝업에 보여 줄 '지금 사이트'의 상태. 이 브라우저가 이미 아는 것만 쓰고 서버에 묻지 않음 */
import { browser } from 'wxt/browser';
import type { Risk } from '../api';
import type { Brand } from './brands';
import { RISK_LABEL } from '../text/copy';
import { extractHost, isOfficial } from './domain';
import type { Message } from '../messages';
import { getCachedBrands, type Settings } from '../settings';

export interface SiteState {
  host: string;
  kind: 'high' | 'caution' | 'official' | 'trusted' | 'clear' | 'off' | 'unchecked';
  title: string;
  note: string;
}

/** 팝업에서 누르는 버튼(새로고침, 신고)에 씀 */
export interface CurrentSite extends SiteState {
  tabId: number;
}

/** 경고한 탭의 방패 아이콘 설명 (다른 주소로 옮기면 크롬이 지움) */
export const tabTitle = (risk: Risk) => `Scam Shield · ${RISK_LABEL[risk]}`;

/** 크롬이 확장을 들여보내지 않는 사이트. 새로고침해도 검사할 수 없음 */
const CLOSED = /^https:\/\/(chromewebstore\.google\.com|chrome\.google\.com\/webstore)(\/|$)/;

/** 새로고침해도 검사하지 못했을 때 (서버가 멈춤, 확장이 들어갈 수 없는 화면). 같은 안내를 되풀이하지 않음 */
export const afterReload = <T extends SiteState>(site: T | null): T | null =>
  site?.kind === 'unchecked' ? { ...site, title: '검사하지 못했습니다', note: '의심되면 주소를 아래에 붙여넣으세요' } : site;

export function siteState(
  url: string,
  /** 그 페이지의 자동 검사 결과. null이면 검사하지 않음 */
  risk: Risk | null,
  settings: Settings,
  brands: Brand[],
): SiteState | null {
  if (!/^https?:/.test(url) || CLOSED.test(url)) return null;
  const host = extractHost(url);
  const of = (kind: SiteState['kind'], title: string, note: string): SiteState => ({ host, kind, title, note });
  const official = brands.find((b) => isOfficial(host, b));
  if (official) return of('official', `${official.name} 공식 사이트입니다`, '공식 주소 목록에 있습니다');
  if (settings.allowlist.includes(host)) return of('trusted', '믿기로 한 사이트', '위험해도 경고하지 않습니다');
  if (risk === 'high') return of('high', '위험한 사이트 같습니다', '비밀번호와 카드번호를 넣지 마세요');
  if (risk === 'caution') return of('caution', '이 사이트를 조심하세요', '비밀번호와 카드번호를 넣지 마세요');
  if (!settings.autoCheck) return of('off', '검사하지 않았습니다', '위험한 사이트 경고가 꺼져 있습니다');
  if (!risk) return of('unchecked', '아직 검사하지 않았습니다', '새로고침하면 검사합니다');
  return of('clear', '경고할 점을 못 찾았습니다', '안전을 보장하지는 않습니다');
}

export async function currentSite(settings: Settings): Promise<CurrentSite | null> {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  if (tab?.id === undefined || !tab.url) return null;
  const [{ brands }, risk] = await Promise.all([
    getCachedBrands(),
    // 설치 전에 열어 둔 탭에는 검사 코드가 없음. 멈춘 탭은 답하지 않으므로 3초까지만 기다림
    Promise.race([
      browser.tabs.sendMessage(tab.id, { type: 'ping' } satisfies Message).then(
        (reply) => (reply as Risk | null | undefined) ?? null,
        () => null,
      ),
      new Promise<null>((r) => setTimeout(() => r(null), 3000)),
    ]),
  ]);
  const state = siteState(tab.url, risk, settings, brands);
  return state && { ...state, tabId: tab.id };
}

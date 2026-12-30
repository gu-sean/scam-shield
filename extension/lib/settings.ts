/** 확장 로컬 저장소: 설치 ID, 자동 검사 설정, 허용 목록, 브랜드 목록 캐시 */
import { browser } from 'wxt/browser';
import { DEFAULT_BRANDS, type Brand } from './site/brands';

const ONE_DAY = 24 * 60 * 60 * 1000;

export interface Settings {
  autoCheck: boolean;
  /** 로그인 화면 내용 검사 (lib/site/page.ts). 페이지 안을 읽으므로 사용자가 직접 켤 때만 함 */
  pageCheck: boolean;
  allowlist: string[];
  /** 경고창과 팝업을 큰 글씨로 보여 줌 (부모님 세대 사용자) */
  largeText: boolean;
  /** 장터 게시글의 "이 거래 검사" 버튼 */
  tradeButton: boolean;
}

export async function getInstallId(): Promise<string> {
  const { installId } = await browser.storage.local.get('installId');
  if (typeof installId === 'string') return installId;
  const fresh = crypto.randomUUID();
  await browser.storage.local.set({ installId: fresh });
  return fresh;
}

export async function getSettings(): Promise<Settings> {
  const { settings } = await browser.storage.local.get('settings');
  const defaults: Settings = { autoCheck: true, pageCheck: false, allowlist: [], largeText: false, tradeButton: true };
  return { ...defaults, ...(settings as Partial<Settings> | undefined) };
}

export async function saveSettings(patch: Partial<Settings>): Promise<Settings> {
  const next = { ...(await getSettings()), ...patch };
  await browser.storage.local.set({ settings: next });
  return next;
}

export async function getCachedBrands(): Promise<{ brands: Brand[]; stale: boolean }> {
  const { brands, brandsFetchedAt } = await browser.storage.local.get(['brands', 'brandsFetchedAt']);
  if (!Array.isArray(brands)) return { brands: DEFAULT_BRANDS, stale: true };
  const stale = typeof brandsFetchedAt !== 'number' || Date.now() - brandsFetchedAt > ONE_DAY;
  return { brands: brands as Brand[], stale };
}

export async function saveBrands(brands: Brand[]): Promise<void> {
  await browser.storage.local.set({ brands, brandsFetchedAt: Date.now() });
}

export interface PrefixList {
  hexLen: number;
  prefixes: Set<string>;
  stale: boolean;
}

/** 위험 호스트 해시 prefix 목록. 아직 받지 못했으면 빈 목록임. */
export async function getCachedPrefixes(): Promise<PrefixList> {
  const { blockPrefixes, blockPrefixLen, blockPrefixesFetchedAt } = await browser.storage.local.get([
    'blockPrefixes',
    'blockPrefixLen',
    'blockPrefixesFetchedAt',
  ]);
  const stale = typeof blockPrefixesFetchedAt !== 'number' || Date.now() - blockPrefixesFetchedAt > ONE_DAY;
  return {
    hexLen: typeof blockPrefixLen === 'number' ? blockPrefixLen : 8,
    prefixes: new Set(Array.isArray(blockPrefixes) ? (blockPrefixes as string[]) : []),
    stale,
  };
}

export async function savePrefixes(prefixes: string[], hexLen: number): Promise<void> {
  await browser.storage.local.set({
    blockPrefixes: prefixes,
    blockPrefixLen: hexLen,
    blockPrefixesFetchedAt: Date.now(),
  });
}

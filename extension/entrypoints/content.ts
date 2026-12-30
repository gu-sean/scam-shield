import { browser } from 'wxt/browser';
import type { Risk } from '@/lib/api';
import type { Brand } from '@/lib/site/brands';
import { analyzeUrl, extractHost, hostPrefix, isOfficial, type LocalSignal } from '@/lib/site/domain';
import { notChecked, reportStatus } from '@/lib/text/copy';
import { listingSite, readListing } from '@/lib/site/listing';
import type { LinkOutcome } from '@/lib/site/link';
import type { CheckLinkReply, CheckTextReply, CheckUrlReply, Message, Recheck, ReportReply, TextCheckOutcome } from '@/lib/messages';
import { judgePage, readPage } from '@/lib/site/page';
import { getCachedBrands, getCachedPrefixes, getSettings, saveSettings } from '@/lib/settings';
import { helpFor, type Situation } from '@/lib/text/help';
import { type ReportOutcome, setLargeText, showBusy, showError, showLinkResult, showStale, showTextResult, showTradeButton, showUrlWarning, type TradeButton, type UrlWarning } from '@/lib/view/ui';

/** 이 페이지의 자동 검사 결과. null이면 아직 검사하지 않음: 팝업이 '문제 없음'으로 보여 주지 않게 함 */
let siteRisk: Risk | null = null;
/** 닫은 경고를 팝업의 '경고 다시 보기'로 다시 띄움 */
let warnAgain: (() => void) | null = null;

/** 확장이 업데이트되거나 꺼져 연결이 끊겼는지 */
const disconnected = () => !browser.runtime?.id;

/** 연결이 끊기면 sendMessage가 거절이 아니라 바로 예외를 던짐. 어느 쪽이든 undefined로 바꿈 */
async function ask<T>(message: Message): Promise<T | undefined> {
  try {
    return await browser.runtime.sendMessage(message);
  } catch {
    return undefined;
  }
}

/** 결과를 기억하고 방패 아이콘에도 표시함 */
function mark(risk: Risk): void {
  siteRisk = risk;
  void ask({ type: 'mark-tab', risk });
}

export default defineContentScript({
  matches: ['http://*/*', 'https://*/*'],
  runAt: 'document_idle',

  async main() {
    // 우클릭 검사 결과는 자동 검사 설정과 상관없이 받음. 큰 글씨 설정은 창을 띄울 때마다 새로 읽음
    browser.runtime.onMessage.addListener((message: Message, _sender, sendResponse) => {
      // ping: 이 페이지의 위험도 (lib/site/site.ts). 나머지: 창을 띄울 수 있다는 답 (background.ts)
      sendResponse(message.type === 'ping' ? siteRisk : true);
      if (message.type === 'ping') return;
      void getSettings().then(({ largeText }) => {
        setLargeText(largeText);
        if (message.type === 'show-warning') warnAgain?.();
        if (message.type === 'show-busy') showBusy(message.link ? 'link' : 'text');
        if (message.type === 'show-link-result') showLink(message.outcome);
        if (message.type === 'show-text-result') showOutcome(message.outcome);
        if (message.type === 'show-error') showError(message.message, () => checkAgain(message.again));
      });
    });

    // 뒤로 가기로 돌아온 페이지는 다시 검사하지 않는데, 크롬은 떠날 때 방패 표시를 지움
    window.addEventListener('pageshow', (e) => {
      if (e.persisted && siteRisk && siteRisk !== 'low') mark(siteRisk);
    });

    if (window.top !== window) return; // iframe 안에서는 자동 검사하지 않음

    const settings = await getSettings();
    setLargeText(settings.largeText);
    if (settings.tradeButton) watchListingPages();
    // '#' 뒤(프래그먼트)는 서버로 보내지 않음: 로그인 토큰이 들어가는 경우가 있고, 판정에도 쓰이지 않음
    const pageUrl = location.origin + location.pathname + location.search;
    const host = extractHost(pageUrl);
    if (!settings.autoCheck || settings.allowlist.includes(host)) return;

    // 로컬 규칙 + 위험 호스트 prefix 대조. 둘 다 아니면 서버에 묻지 않음 (방문 기록을 보내지 않음)
    const [{ brands }, prefixList] = await Promise.all([getCachedBrands(), getCachedPrefixes()]);
    const local: LocalSignal[] = analyzeUrl(pageUrl, brands);
    if (prefixList.prefixes.size > 0 && prefixList.prefixes.has(await hostPrefix(host, prefixList.hexLen))) {
      local.push({ code: 'BLOCKLIST_PREFIX', message: '위험 사이트 목록에 있는 주소와 비슷합니다' });
    }
    if (local.length === 0) siteRisk = 'low';
    else if (await warnIfRisky(pageUrl, local, brands)) return;
    if (!settings.pageCheck) return;

    // 사용자가 켰을 때만: 로그인 화면 내용을 확장 안에서 봄. 로그인 칸을 늦게 그리는 사이트가 있어 세 번 봄
    for (const wait of [0, 2000, 4000]) {
      await new Promise((r) => setTimeout(r, wait));
      // 여기서 걸린 주소는 '?' 뒤도 보내지 않음
      const url = location.origin + location.pathname;
      const found = judgePage(readPage(document, url), brands);
      if (found.length === 0) continue;
      await warnIfRisky(url, found, brands);
      return;
    }
  },
});

/** 경고를 띄우고, 닫은 뒤 다시 볼 수 있게 기억함 */
function warn(warning: UrlWarning): ReturnType<typeof showUrlWarning> {
  warnAgain = () => showUrlWarning(warning);
  return showUrlWarning(warning);
}

/** 이만큼 기다려도 서버 답이 없으면 로컬 규칙으로 먼저 경고함 */
const SLOW_MS = 2500;

/** 서버에 확인하고 '주의' 이상이면 경고창을 띄움. 띄웠으면 true */
async function warnIfRisky(pageUrl: string, local: LocalSignal[], brands: Brand[]): Promise<boolean> {
  const host = extractHost(pageUrl);
  let ignored = false;
  const onIgnore = async () => {
    if (disconnected()) return showStale();
    ignored = true;
    warnAgain = null;
    mark('low');
    const { allowlist } = await getSettings();
    if (!allowlist.includes(host)) await saveSettings({ allowlist: [...allowlist, host] });
  };
  const branded = local.find((s) => s.brand);
  const officialDomain = branded?.official ?? branded?.brand?.official_domains[0];
  const localOfficial = officialDomain ? `https://${officialDomain}` : null;
  const brandOf = (url: string | null) => (url ? brands.find((b) => isOfficial(extractHost(url), b))?.name : undefined);
  const onFeedback = () =>
    send({ type: 'send-feedback', kind: 'false_positive', target: 'url', input: pageUrl });

  // 서버 확인 없이 로컬 규칙만으로 띄우는 '주의'.
  // prefix 일치만 있을 때는 해시 충돌일 수 있으므로 서버 확인 없이 경고하지 않음
  const reasons = local.filter((s) => s.code !== 'BLOCKLIST_PREFIX').map((s) => s.message);
  const warnLocally = () => {
    mark('caution');
    return warn({
      risk: 'caution',
      reasons,
      officialUrl: localOfficial,
      brand: brandOf(localOfficial),
      attribution: [],
      advisoryUrl: null,
      learnMoreUrl: null,
      onIgnore,
      onFeedback,
      onHelp: () => openHelp('info'),
    });
  };

  // 서버가 느리면 먼저 '주의'를 띄우고, 답이 오면 바꾸거나 거둠. 기다리는 사이에 비밀번호를 넣을 수 있음
  let early: ReturnType<typeof warnLocally> | null = null;
  const slow = reasons.length ? setTimeout(() => (early = warnLocally()), SLOW_MS) : undefined;
  const reply = await ask<CheckUrlReply>({ type: 'check-url', url: pageUrl, localSignals: local.map((s) => s.code) });
  clearTimeout(slow);
  const shown = early as ReturnType<typeof warnLocally> | null;
  if (ignored) return true;

  if (reply?.ok) {
    if (reply.data.risk === 'low') {
      if (shown) mark('low');
      shown?.close();
      warnAgain = null;
      siteRisk = 'low';
      return false;
    }
    mark(reply.data.risk);
    const warning: UrlWarning = {
      risk: reply.data.risk,
      reasons: reply.data.reasons.map((r) => r.message),
      officialUrl: reply.data.official_url ?? localOfficial,
      brand: brandOf(reply.data.official_url ?? localOfficial),
      attribution: reply.data.attribution,
      advisoryUrl: reply.data.advisory_url,
      learnMoreUrl: reply.data.learn_more_url,
      onIgnore,
      onFeedback,
      onHelp: () => openHelp('info'),
    };
    warnAgain = () => showUrlWarning(warning);
    // 이미 '주의'를 띄웠으면 '높음'이거나 새로 알릴 것(공식 주소, 출처)이 있을 때만 바꾼다:
    // 닫은 창을 또 띄우거나, 읽고 누르던 창("이 사이트 믿기" 확인)이 사라지지 않게
    const news = warning.officialUrl !== localOfficial || warning.attribution.length > 0;
    if (!shown || reply.data.risk === 'high' || (shown.open() && news)) warnAgain();
    return true;
  }

  if (reasons.length === 0) return false;
  if (!shown) warnLocally();
  return true;
}

/**
 * 중고거래 게시글 화면이면 "이 거래 검사" 버튼을 띄움. 번개장터·당근은 화면을 새로 불러오지 않고 주소만 바꾸므로
 * 주소가 바뀌는지 1초마다 봄. 사이트가 화면을 그리며 버튼을 지웠으면 같은 주소여도 다시 붙임
 * 버튼은 누를 때만 글을 읽어 보냄 (자동으로 보내지 않음)
 */
function watchListingPages(): void {
  let lastUrl = '';
  let button: TradeButton | null = null;
  /** 검사한 글의 경로와 그 창. 다른 글로 옮기면 앞 글의 결과를 남기지 않음 */
  let checked: { path: string; close: () => void } | null = null;
  const update = () => {
    if (checked && location.pathname !== checked.path) {
      checked.close();
      checked = null;
    }
    if (button?.hidden()) return; // ×로 숨겼으면 다른 글로 옮겨도 다시 띄우지 않음
    if (location.href === lastUrl && !button?.lost()) return;
    lastUrl = location.href;
    button?.remove();
    button = null;
    const site = listingSite(location.href);
    if (!site) return;
    const run = async (): Promise<void> => {
      if (disconnected()) return showStale();
      const { largeText } = await getSettings();
      setLargeText(largeText);
      const mine = { path: location.pathname, close: showBusy('listing') };
      checked = mine;
      const moved = () => checked !== mine || location.pathname !== mine.path;
      // 버튼이 글보다 먼저 뜨는 때가 있음. 판매 글이 나오고 더 바뀌지 않을 때까지 잠깐(최대 5초) 기다림
      let { text } = readListing(document);
      for (let i = 0; i < 17 && !moved(); i++) {
        await new Promise((r) => setTimeout(r, 300));
        const now = readListing(document);
        const settled = now.sure && now.text === text;
        text = now.text;
        if (settled) break;
      }
      if (moved()) return mine.close();
      if (!text) {
        mine.close = showError('게시글 내용을 읽지 못했습니다. 글을 드래그한 뒤 우클릭 → "사기인지 검사"를 써 주세요.');
        return;
      }
      const reply = await ask<CheckTextReply>({ type: 'check-text', text, listing: true });
      if (moved()) return mine.close();
      if (reply?.ok) mine.close = showOutcome(reply.data, 'trade');
      else mine.close = showError(reply?.error ?? notChecked(NO_REPLY, 'text'), () => void run());
    };
    button = showTradeButton(site.name, run);
  };
  update();
  setInterval(update, 1000);
}

const NO_REPLY = '검사 결과를 받지 못했습니다. 이 페이지를 새로고침하고 다시 시도하세요.';

/** 오류 창의 '다시 검사'. 최상위 함수가 자기를 부르면 WXT가 설정을 읽을 때 걷어 내지 못해 빌드가 멈추므로, 안쪽 함수로 되풀이함 */
function checkAgain(message: Recheck): void {
  const run = async (): Promise<void> => {
    if (disconnected()) return showStale();
    showBusy(message.type === 'check-link' ? 'link' : 'text');
    let error: string | undefined;
    if (message.type === 'check-link') {
      const reply = await ask<CheckLinkReply>(message);
      if (reply?.ok) return showLink(reply.data);
      error = reply?.error;
    } else {
      const reply = await ask<CheckTextReply>(message);
      if (reply?.ok) return void showOutcome(reply.data);
      error = reply?.error;
    }
    showError(error ?? notChecked(NO_REPLY, message.type === 'check-link' ? 'link' : 'text'), () => void run());
  };
  void run();
}

function showLink(outcome: LinkOutcome): void {
  const kind = outcome.result.risk === 'low' ? 'false_negative' : 'false_positive';
  showLinkResult(outcome, {
    onHelp: () => openHelp('info'),
    onFeedback: () => send({ type: 'send-feedback', kind, target: 'url', input: outcome.url }),
  });
}

/** 피해 대처 화면을 새 탭에서 열기 */
function openHelp(situation: Situation): void {
  if (disconnected()) showStale();
  else void ask({ type: 'open-help', situation });
}

async function send(message: Message): Promise<ReportOutcome> {
  if (disconnected()) return { text: '새로고침한 뒤 신고하세요', sent: false };
  const reply = await ask<ReportReply>(message);
  return { text: reportStatus(reply), sent: reply?.ok === true };
}

function showOutcome({ result, masked, identifiers, links, cut, llmError }: TextCheckOutcome, help: Situation = helpFor(result)): () => void {
  return showTextResult(result, links, {
    onHelp: () => openHelp(help),
    onFeedback: () =>
      send({
        type: 'send-feedback',
        kind: result.risk === 'low' ? 'false_negative' : 'false_positive',
        target: 'text',
        input: masked,
      }),
    onReportIdentifiers: identifiers.length ? () => send({ type: 'report-identifiers', identifiers }) : null,
  }, { cut, llmError });
}

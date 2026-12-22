import { browser } from 'wxt/browser';
import { analyzeUrl, extractHost, hostPrefix, type LocalSignal } from '@/lib/domain';
import { reportStatus } from '@/lib/copy';
import { listingSite, readListing } from '@/lib/listing';
import type { CheckTextReply, CheckUrlReply, Message, ReportReply, TextCheckOutcome } from '@/lib/messages';
import { judgePage, readPage } from '@/lib/page';
import { getCachedBrands, getCachedPrefixes, getSettings, saveSettings } from '@/lib/settings';
import { setLargeText, showError, showTextResult, showTradeButton, showUrlWarning, type TradeButton } from '@/lib/ui';

export default defineContentScript({
  matches: ['http://*/*', 'https://*/*'],
  runAt: 'document_idle',

  async main() {
    // 우클릭 검사 결과는 자동 검사 설정과 상관없이 받는다. 큰 글씨 설정은 창을 띄울 때마다 새로 읽는다
    browser.runtime.onMessage.addListener((message: Message) => {
      void getSettings().then(({ largeText }) => {
        setLargeText(largeText);
        if (message.type === 'show-text-result') showOutcome(message.outcome);
        if (message.type === 'show-error') showError(message.message);
      });
    });

    if (window.top !== window) return; // iframe 안에서는 자동 검사하지 않는다

    const settings = await getSettings();
    setLargeText(settings.largeText);
    watchListingPages();
    // '#' 뒤(프래그먼트)는 서버로 보내지 않는다: 로그인 토큰이 들어가는 경우가 있고, 판정에도 쓰이지 않는다
    const pageUrl = location.origin + location.pathname + location.search;
    const host = extractHost(pageUrl);
    if (!settings.autoCheck || settings.allowlist.includes(host)) return;

    // 1단계: 로컬 규칙 + 위험 호스트 prefix 대조. 둘 다 아니면 서버에 묻지 않는다 (방문 기록을 보내지 않음)
    const [{ brands }, prefixList] = await Promise.all([getCachedBrands(), getCachedPrefixes()]);
    const local: LocalSignal[] = analyzeUrl(pageUrl, brands);
    if (prefixList.prefixes.size > 0 && prefixList.prefixes.has(await hostPrefix(host, prefixList.hexLen))) {
      local.push({ code: 'BLOCKLIST_PREFIX', message: '위험 사이트 목록에 있는 주소와 비슷합니다' });
    }
    if (local.length > 0 && (await warnIfRisky(pageUrl, local))) return;
    if (!settings.pageCheck) return;

    // 2단계 (사용자가 켰을 때만): 로그인 화면 내용을 확장 안에서 본다. 로그인 칸을 늦게 그리는 사이트가 있어 세 번 본다
    for (const wait of [0, 2000, 4000]) {
      await new Promise((r) => setTimeout(r, wait));
      // 여기서 걸린 주소는 '?' 뒤도 보내지 않는다
      const url = location.origin + location.pathname;
      const found = judgePage(readPage(document, url), brands);
      if (found.length === 0) continue;
      await warnIfRisky(url, found);
      return;
    }
  },
});

/** 서버에 확인하고 '주의' 이상이면 경고창을 띄운다. 띄웠으면 true */
async function warnIfRisky(pageUrl: string, local: LocalSignal[]): Promise<boolean> {
  const host = extractHost(pageUrl);
  const reply: CheckUrlReply | undefined = await browser.runtime
    .sendMessage({ type: 'check-url', url: pageUrl, localSignals: local.map((s) => s.code) } satisfies Message)
    .catch(() => undefined);

  const onIgnore = async () => {
    const { allowlist } = await getSettings();
    if (!allowlist.includes(host)) await saveSettings({ allowlist: [...allowlist, host] });
  };
  const officialDomain = local.find((s) => s.brand)?.brand?.official_domains[0];
  const localOfficial = officialDomain ? `https://${officialDomain}` : null;
  const onFeedback = () =>
    send({ type: 'send-feedback', kind: 'false_positive', target: 'url', input: pageUrl });

  if (reply?.ok) {
    if (reply.data.risk === 'low') return false;
    showUrlWarning({
      risk: reply.data.risk,
      reasons: reply.data.reasons.map((r) => r.message),
      officialUrl: reply.data.official_url ?? localOfficial,
      attribution: reply.data.attribution,
      advisoryUrl: reply.data.advisory_url,
      learnMoreUrl: reply.data.learn_more_url,
      onIgnore,
      onFeedback,
    });
    return true;
  }

  // 서버가 응답하지 않으면 로컬 규칙 결과만으로 '주의'를 띄운다.
  // prefix 일치만 있을 때는 해시 충돌일 수 있으므로 서버 확인 없이 경고하지 않는다.
  if (local.every((s) => s.code === 'BLOCKLIST_PREFIX')) return false;
  showUrlWarning({
    risk: 'caution',
    reasons: local.filter((s) => s.code !== 'BLOCKLIST_PREFIX').map((s) => s.message),
    officialUrl: localOfficial,
    attribution: [],
    advisoryUrl: null,
    learnMoreUrl: null,
    onIgnore,
    onFeedback,
  });
  return true;
}

/**
 * 중고거래 게시글 화면이면 "이 거래 검사" 버튼을 띄운다. 번개장터·당근은 화면을 새로 불러오지 않고 주소만 바꾸므로
 * 주소가 바뀌는지 1초마다 본다. 사이트가 화면을 그리며 버튼을 지웠으면 같은 주소여도 다시 붙인다.
 * 버튼은 누를 때만 글을 읽어 보낸다 (자동으로 보내지 않음).
 */
function watchListingPages(): void {
  let lastUrl = '';
  let button: TradeButton | null = null;
  const update = () => {
    if (location.href === lastUrl && !button?.lost()) return;
    lastUrl = location.href;
    button?.remove();
    button = null;
    const site = listingSite(location.href);
    if (!site) return;
    button = showTradeButton(site.name, async () => {
      const { largeText } = await getSettings();
      setLargeText(largeText);
      const text = readListing(document);
      if (!text) {
        showError('게시글 내용을 읽지 못했습니다. 글을 드래그한 뒤 우클릭 → "사기 의심 검사"를 써 주세요.');
        return;
      }
      const reply: CheckTextReply | undefined = await browser.runtime
        .sendMessage({ type: 'check-text', text } satisfies Message)
        .catch(() => undefined);
      if (reply?.ok) showOutcome(reply.data);
      else showError(reply?.error ?? '분석 서버에 연결하지 못했습니다.');
    });
  };
  update();
  setInterval(update, 1000);
}

async function send(message: Message): Promise<string> {
  const reply: ReportReply | undefined = await browser.runtime.sendMessage(message).catch(() => undefined);
  return reportStatus(reply);
}

function showOutcome({ result, masked, identifiers }: TextCheckOutcome): void {
  showTextResult(result, {
    onFeedback: () =>
      send({
        type: 'send-feedback',
        kind: result.risk === 'low' ? 'false_negative' : 'false_positive',
        target: 'text',
        input: masked,
      }),
    onReportIdentifiers: identifiers.length ? () => send({ type: 'report-identifiers', identifiers }) : null,
  });
}

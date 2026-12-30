import { browser } from 'wxt/browser';
import { ApiError, api, errorMessage } from '@/lib/api';
import type { FeedbackKind, Risk, TextCheckResult, UrlCheckResult } from '@/lib/api';
import type { FileFacts } from '@/lib/media/file';
import type { CheckFileReply, CheckLinkReply, CheckTextReply, CheckUrlReply, Message, ReportReply } from '@/lib/messages';
import { MAX_CHECK, extractIdentifiers, hiddenAddress, type Identifier, maskForServer, maskText, splitText } from '@/lib/text/mask';
import { isUnchecked, notChecked, uncheckedSummary } from '@/lib/text/copy';
import { analyzeUrl, extractHost, isOfficial } from '@/lib/site/domain';
import { helpFor, helpForFile, helpPath } from '@/lib/text/help';
import { hostOf, preview, recordHistory, shortName } from '@/lib/history';
import { FORGET_ALARM, forgetCheck, keepCheck } from '@/lib/kept';
import { linksInText, linkText, type LinkText, localLinkResult } from '@/lib/site/link';
import { forListing } from '@/lib/site/listing';
import { askLlm, getLlmConfig, LlmError } from '@/lib/text/llm';
import { qrUrl } from '@/lib/media/ocr-text';
import { tabTitle } from '@/lib/site/site';
import { getCachedBrands, getCachedPrefixes, getInstallId, saveBrands, savePrefixes } from '@/lib/settings';

const MENU_ID = 'scam-shield-check-selection';
const LINK_MENU_ID = 'scam-shield-check-link';
const REFRESH_ALARM = 'scam-shield-refresh-lists';

/** 결과끼리 견주는 값: 점수, 같으면 확인이 필요한 쪽 */
const weight = (r: TextCheckResult) => (r.risk === 'low' ? (isUnchecked(r) ? 1 : 0) : 1 + r.score);

async function checkText(raw: string, listing = false): Promise<CheckTextReply> {
  const text = raw.trim();
  const whole = maskText(text);
  const parts = splitText(whole);
  if (!parts.length) return { ok: false, error: '검사할 텍스트가 없습니다.' };
  try {
    // 원문은 보내지 않음: 마스킹한 텍스트 + 계좌·전화번호 해시만 전송
    const [installId, identifiers] = await Promise.all([getInstallId(), extractIdentifiers(text)]);
    const hashes = identifiers.map((i) => i.hash);
    const hidden = hiddenAddress(text);
    const checked = await Promise.all(
      parts.map(async (masked) => ({ masked, result: await api.checkText(installId, masked, hashes, hidden) })),
    );
    // 긴 글은 가장 위험한 조각의 결과를 보여 줌. 같으면 최근 말이 있는 뒤쪽
    const pick = () => checked.reduce((a, b) => (weight(b.result) >= weight(a.result) ? b : a));
    let worst = pick();
    let llmError: string | undefined;
    // 서버가 'AI에 물어볼 만하다'고 돌려준 질문을 사용자 키로 직접 묻고, 답을 붙여 다시 판정받음
    const question = worst.result.llm_request;
    const llm = question ? await getLlmConfig() : null;
    if (question && llm) {
      try {
        const verdict = await askLlm(llm, question);
        if (verdict.verdict !== 'unsure') {
          worst.result = await api.checkText(installId, worst.masked, hashes, hidden, verdict);
          worst = pick(); // AI가 괜찮다고 한 조각 말고 다른 조각이 위험할 수 있음
        }
      } catch (err) {
        if (err instanceof ApiError) throw err;
        llmError = err instanceof LlmError ? err.message : 'AI 서비스에 연결하지 못했습니다.';
      }
    }
    const { masked } = worst;
    const result = listing ? forListing(worst.result) : worst.result;
    void recordHistory({ at: Date.now(), kind: 'text', risk: result.risk, score: result.score, label: preview(masked), reasons: result.signals, help: helpFor(result), ...((result.risk !== 'low' || isUnchecked(result)) && { actions: result.actions }), ...(isUnchecked(result) ? { unchecked: true, summary: uncheckedSummary(result.summary) } : { summary: result.summary }) });
    return { ok: true, data: { result, masked, identifiers, llmError, cut: whole.trim().length > MAX_CHECK, links: linksInText(text, (await getCachedBrands()).brands) } };
  } catch (err) {
    return { ok: false, error: notChecked(errorMessage(err), 'text') };
  }
}

/** 서버가 받는 주소 길이. 광고·로그인 주소는 더 길 때가 있고, 판정에 쓰는 사이트 이름은 앞에 있음 */
const MAX_URL = 2048;

async function askUrl(url: string, localSignals: string[]): Promise<CheckUrlReply> {
  try {
    return { ok: true, data: await api.checkUrl(await getInstallId(), url.slice(0, MAX_URL), localSignals) };
  } catch (err) {
    return { ok: false, error: errorMessage(err) };
  }
}

function recordUrl(kind: 'url' | 'link', url: string, result: UrlCheckResult, text?: LinkText): void {
  void recordHistory({
    at: Date.now(),
    kind,
    risk: result.risk,
    score: result.score,
    label: hostOf(url),
    reasons: result.reasons.map((r) => r.message),
    ...(text && { title: text.title, summary: text.summary }),
    ...(text?.tone === 'none' && { unchecked: true }),
  });
}

/** 지금 들어간 사이트 */
async function checkUrl(url: string, localSignals: string[]): Promise<CheckUrlReply> {
  const reply = await askUrl(url, localSignals);
  if (reply.ok) recordUrl('url', url, reply.data);
  return reply;
}

/** 링크를 들어가지 않고 주소만 검사함 */
async function checkLink(url: string): Promise<CheckLinkReply> {
  const { brands } = await getCachedBrands();
  const local = analyzeUrl(url, brands);
  const reply = await askUrl(url, local.map((s) => s.code));
  const result = reply.ok ? reply.data : localLinkResult(local);
  if (!result) return { ok: false, error: reply.ok ? '' : notChecked(reply.error, 'link') };
  const text = linkText(url, result.risk, brands);
  recordUrl('link', url, result, text);
  const official = result.official_url;
  const brand = official ? brands.find((b) => isOfficial(extractHost(official), b))?.name : undefined;
  return { ok: true, data: { url, text, result, brand } };
}

async function checkFile(name: string, facts: FileFacts): Promise<CheckFileReply> {
  try {
    const result = await api.checkFile(await getInstallId(), facts);
    void recordHistory({ at: Date.now(), kind: 'file', risk: result.risk, score: result.score, label: shortName(maskText(name), 120), summary: result.summary, reasons: result.reasons.map((r) => r.message), help: helpForFile(result.reasons), ...(result.risk !== 'low' && { actions: result.actions }) });
    return { ok: true, data: result };
  } catch (err) {
    return { ok: false, error: notChecked(errorMessage(err), 'file') };
  }
}

/** 결과가 틀렸다는 신고. 텍스트는 마스킹한 본문만, URL은 검사했던 주소를 보냄 (서버는 호스트까지만 저장) */
async function sendFeedback(kind: FeedbackKind, target: 'url' | 'text', input: string): Promise<ReportReply> {
  try {
    const body = target === 'text' ? maskForServer(input) : input.slice(0, MAX_URL);
    return { ok: true, data: (await api.feedback(await getInstallId(), kind, target, body)).received };
  } catch (err) {
    return { ok: false, error: errorMessage(err) };
  }
}

async function reportIdentifiers(identifiers: Identifier[]): Promise<ReportReply> {
  try {
    const installId = await getInstallId();
    for (const i of identifiers.slice(0, 10)) await api.reportIdentifier(installId, i.kind, i.hash);
    return { ok: true, data: true };
  } catch (err) {
    return { ok: false, error: errorMessage(err) };
  }
}

/** 브랜드 목록과 위험 호스트 prefix 목록을 하루 한 번(확장을 설치·업데이트하면 바로) 새로 받음. 서버가 꺼져 있으면 갖고 있던 목록을 씀. */
async function refreshLists(now = false): Promise<void> {
  const installId = await getInstallId();
  const [brands, prefixes] = await Promise.all([getCachedBrands(), getCachedPrefixes()]);
  await Promise.allSettled([
    (now || brands.stale) && api.brands(installId).then(saveBrands),
    (now || prefixes.stale) && api.blocklistPrefixes(installId).then((p) => savePrefixes(p.prefixes, p.prefix_hex_len)),
  ]);
}

/** 경고창을 닫아도 남는 표시: 위험한 탭의 방패 아이콘에 '!'. 다른 주소로 옮기면 크롬이 지움 */
async function markTab(tabId: number, risk: Risk, documentId?: string): Promise<void> {
  // 답을 기다리는 사이 다른 페이지로 옮겼으면, 그 페이지에 앞 페이지의 표시가 붙지 않게 함
  if (documentId) {
    const there = await browser.tabs.sendMessage(tabId, { type: 'ping' }, { documentId }).then(
      () => true,
      () => false,
    );
    if (!there) return;
  }
  void browser.action.setBadgeText({ tabId, text: risk === 'low' ? '' : '!' });
  await browser.action.setTitle({ tabId, title: risk === 'low' ? browser.runtime.getManifest().name : tabTitle(risk) });
  if (risk === 'low') return;
  void browser.action.setBadgeBackgroundColor({ tabId, color: risk === 'high' ? '#c4231c' : '#ffd36b' });
  void browser.action.setBadgeTextColor({ tabId, color: risk === 'high' ? '#ffffff' : '#3d2600' });
}

export default defineBackground(() => {
  browser.runtime.onInstalled.addListener(({ reason }) => {
    browser.contextMenus.create({ id: MENU_ID, title: '사기인지 검사', contexts: ['selection'] });
    browser.contextMenus.create({
      id: LINK_MENU_ID,
      title: '링크 검사 (들어가지 않음)',
      contexts: ['link'],
      targetUrlPatterns: ['http://*/*', 'https://*/*'],
    });
    // 처음 설치할 때만 안내 화면을 띄움 (업데이트 때는 열지 않음)
    if (reason === 'install') void browser.tabs.create({ url: browser.runtime.getURL('/welcome.html') });
    void browser.alarms.create(REFRESH_ALARM, { periodInMinutes: 6 * 60 });
    void refreshLists(true);
  });
  browser.runtime.onStartup.addListener(() => void refreshLists());
  browser.alarms.onAlarm.addListener((alarm) => {
    if (alarm.name === REFRESH_ALARM) void refreshLists();
    if (alarm.name === FORGET_ALARM) void forgetCheck();
  });

  browser.contextMenus.onClicked.addListener(async (info, tab) => {
    if (tab?.id === undefined) return;
    // '#' 뒤는 떼고 보냄
    const link = info.menuItemId === LINK_MENU_ID ? qrUrl(info.linkUrl ?? '') : null;
    if (!link && info.menuItemId !== MENU_ID) return;
    const text = link ?? info.selectionText ?? '';
    const show = (message: Message) =>
      browser.tabs.sendMessage(tab.id!, message).then(
        () => true,
        () => false,
      );
    // 창을 띄울 수 없는 탭(설치 전에 열어 둔 탭, PDF, 크롬 화면)에서는 팝업에서 이어서 검사함
    const inPopup = async (kept: Parameters<typeof keepCheck>[0]) => {
      await keepCheck(kept);
      await browser.action.openPopup().catch(() => browser.tabs.create({ url: browser.runtime.getURL('/popup.html') }));
    };
    if (!(await show({ type: 'show-busy', link: link !== null }))) return inPopup({ text, run: true });
    // 기다리는 사이 탭을 닫았거나 창을 띄울 수 없는 곳으로 옮겼으면 결과를 버리지 않고 팝업에 보여 줌. 실패했으면 팝업에서 다시 검사함
    if (link) {
      const reply = await checkLink(link);
      const shown = await show(reply.ok ? { type: 'show-link-result', outcome: reply.data } : { type: 'show-error', message: reply.error, again: { type: 'check-link', url: link } });
      if (!shown) await inPopup(reply.ok ? { text, link: reply.data } : { text, run: true });
      return;
    }
    const reply = await checkText(text);
    const shown = await show(reply.ok ? { type: 'show-text-result', outcome: reply.data } : { type: 'show-error', message: reply.error, again: { type: 'check-text', text } });
    if (!shown) await inPopup(reply.ok ? { text, outcome: reply.data } : { text, run: true });
  });

  browser.runtime.onMessage.addListener((message: Message, sender, sendResponse) => {
    if (message.type === 'mark-tab') {
      if (sender.tab?.id === undefined) return false;
      void markTab(sender.tab.id, message.risk, sender.documentId).then(() => sendResponse(true));
      return true;
    }
    if (message.type === 'open-help') {
      void browser.tabs.create({ url: browser.runtime.getURL(helpPath(message.situation)) });
      return false;
    }
    if (message.type === 'check-url') {
      void checkUrl(message.url, message.localSignals).then(sendResponse);
      return true; // 비동기 응답
    }
    if (message.type === 'check-text') {
      void checkText(message.text, message.listing).then(async (reply) => {
        if (message.keep && reply.ok) await keepCheck({ text: message.text, outcome: reply.data });
        sendResponse(reply);
      });
      return true;
    }
    if (message.type === 'check-link') {
      void checkLink(message.url).then(async (reply) => {
        if (message.keep && reply.ok) await keepCheck({ text: message.keep, link: reply.data });
        sendResponse(reply);
      });
      return true;
    }
    if (message.type === 'check-file') {
      void checkFile(message.name, message.facts).then(sendResponse);
      return true;
    }
    if (message.type === 'send-feedback') {
      void sendFeedback(message.kind, message.target, message.input).then(sendResponse);
      return true;
    }
    if (message.type === 'report-identifiers') {
      void reportIdentifiers(message.identifiers).then(sendResponse);
      return true;
    }
    return false;
  });
});

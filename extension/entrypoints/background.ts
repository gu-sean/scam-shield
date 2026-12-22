import { browser } from 'wxt/browser';
import { ApiError, api } from '@/lib/api';
import type { FeedbackKind } from '@/lib/api';
import type { FileFacts } from '@/lib/file';
import type { CheckFileReply, CheckTextReply, CheckUrlReply, Message, ReportReply } from '@/lib/messages';
import { extractIdentifiers, fitText, type Identifier, maskForServer, maskText } from '@/lib/mask';
import { hostOf, preview, recordHistory } from '@/lib/history';
import { askLlm, getLlmConfig, LlmError } from '@/lib/llm';
import { getCachedBrands, getCachedPrefixes, getInstallId, saveBrands, savePrefixes } from '@/lib/settings';

const MENU_ID = 'scam-shield-check-selection';
const REFRESH_ALARM = 'scam-shield-refresh-lists';

function errorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 429) return '검사 요청이 너무 많습니다. 잠시 후 다시 시도하세요.';
  if (err instanceof ApiError) return err.message;
  return '분석 서버에 연결하지 못했습니다.';
}

async function checkText(raw: string): Promise<CheckTextReply> {
  const text = fitText(raw);
  if (!text) return { ok: false, error: '검사할 텍스트가 없습니다.' };
  try {
    // 원문은 보내지 않는다: 마스킹한 텍스트 + 계좌·전화번호 해시만 전송
    const [installId, identifiers] = await Promise.all([getInstallId(), extractIdentifiers(text)]);
    const masked = maskForServer(text);
    const hashes = identifiers.map((i) => i.hash);
    let result = await api.checkText(installId, masked, hashes);
    let llmError: string | undefined;
    // 서버가 'AI에 물어볼 만하다'고 돌려준 질문을 사용자 키로 직접 묻고, 답을 붙여 다시 판정받는다
    const llm = result.llm_request ? await getLlmConfig() : null;
    if (result.llm_request && llm) {
      try {
        const verdict = await askLlm(llm, result.llm_request);
        if (verdict.verdict !== 'unsure') result = await api.checkText(installId, masked, hashes, verdict);
      } catch (err) {
        if (err instanceof ApiError) throw err;
        llmError = err instanceof LlmError ? err.message : 'AI 서비스에 연결하지 못했습니다.';
      }
    }
    void recordHistory({ at: Date.now(), kind: 'text', risk: result.risk, score: result.score, label: preview(masked) });
    return { ok: true, data: { result, masked, identifiers, llmError } };
  } catch (err) {
    return { ok: false, error: errorMessage(err) };
  }
}

async function checkUrl(url: string, localSignals: string[]): Promise<CheckUrlReply> {
  try {
    const result = await api.checkUrl(await getInstallId(), url, localSignals);
    void recordHistory({ at: Date.now(), kind: 'url', risk: result.risk, score: result.score, label: hostOf(url) });
    return { ok: true, data: result };
  } catch (err) {
    return { ok: false, error: errorMessage(err) };
  }
}

async function checkFile(name: string, facts: FileFacts): Promise<CheckFileReply> {
  try {
    const result = await api.checkFile(await getInstallId(), facts);
    void recordHistory({ at: Date.now(), kind: 'file', risk: result.risk, score: result.score, label: preview(maskText(name)) });
    return { ok: true, data: result };
  } catch (err) {
    return { ok: false, error: errorMessage(err) };
  }
}

/** 결과가 틀렸다는 신고. 텍스트는 마스킹한 본문만, URL은 검사했던 주소를 보낸다 (서버는 호스트까지만 저장). */
async function sendFeedback(kind: FeedbackKind, target: 'url' | 'text', input: string): Promise<ReportReply> {
  try {
    const body = target === 'text' ? maskForServer(input) : input;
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

/** 브랜드 목록과 위험 호스트 prefix 목록을 하루 한 번 새로 받는다. 서버가 꺼져 있으면 갖고 있던 목록을 쓴다. */
async function refreshListsIfStale(): Promise<void> {
  const installId = await getInstallId();
  const [brands, prefixes] = await Promise.all([getCachedBrands(), getCachedPrefixes()]);
  await Promise.allSettled([
    brands.stale && api.brands(installId).then(saveBrands),
    prefixes.stale && api.blocklistPrefixes(installId).then((p) => savePrefixes(p.prefixes, p.prefix_hex_len)),
  ]);
}

export default defineBackground(() => {
  browser.runtime.onInstalled.addListener(({ reason }) => {
    browser.contextMenus.create({ id: MENU_ID, title: '사기 의심 검사', contexts: ['selection'] });
    // 처음 설치할 때만 안내 화면을 연다 (업데이트 때는 열지 않음)
    if (reason === 'install') void browser.tabs.create({ url: browser.runtime.getURL('/welcome.html') });
    void browser.alarms.create(REFRESH_ALARM, { periodInMinutes: 6 * 60 });
    void refreshListsIfStale();
  });
  browser.runtime.onStartup.addListener(() => void refreshListsIfStale());
  browser.alarms.onAlarm.addListener((alarm) => {
    if (alarm.name === REFRESH_ALARM) void refreshListsIfStale();
  });

  browser.contextMenus.onClicked.addListener(async (info, tab) => {
    if (info.menuItemId !== MENU_ID || tab?.id === undefined) return;
    const reply = await checkText(info.selectionText ?? '');
    const message: Message = reply.ok
      ? { type: 'show-text-result', outcome: reply.data }
      : { type: 'show-error', message: reply.error };
    await browser.tabs.sendMessage(tab.id, message).catch(() => {
      // 크롬 내부 페이지 등 콘텐츠 스크립트가 없는 탭
    });
  });

  browser.runtime.onMessage.addListener((message: Message, _sender, sendResponse) => {
    if (message.type === 'check-url') {
      void checkUrl(message.url, message.localSignals).then(sendResponse);
      return true; // 비동기 응답
    }
    if (message.type === 'check-text') {
      void checkText(message.text).then(sendResponse);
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

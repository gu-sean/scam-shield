/** 팝업: 글 검사, 결과 복사, 지금 사이트 */
import { writeFileSync } from 'node:fs';
import { POPUP_TEXT, check, sleep } from './common.mjs';

export default async function (t) {
  const { evaluate, extId, light, open, options, send } = t;

  const popup = await open(`chrome-extension://${extId}/popup.html`);
  await light(popup);
  await sleep(1000);
  await evaluate(
    popup,
    `(() => {
      const ta = document.querySelector('textarea');
      const set = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
      set.call(ta, ${JSON.stringify(POPUP_TEXT)});
      ta.dispatchEvent(new Event('input', { bubbles: true }));
    })()`,
  );
  await sleep(300);
  const locked = await evaluate(popup, "[...document.querySelectorAll('button')].find(b => b.textContent.includes('사기인지 검사')).click(); Promise.resolve().then(() => document.querySelector('textarea').readOnly)");
  check('팝업: 검사하는 동안 글을 고칠 수 없음', locked === true, `${locked}`);
  let verdict = '';
  for (let i = 0; i < 30 && !verdict; i++) {
    await sleep(500);
    verdict = await evaluate(popup, "document.querySelector('.result h2')?.textContent ?? ''");
  }
  check('팝업 메시지 검사', /사기가 의심|조심하세요/.test(verdict), verdict || '결과 없음');
  if (process.env.E2E_SHOTS) {
    await send('Emulation.setDeviceMetricsOverride', { width: 400, height: 900, deviceScaleFactor: 1, mobile: false }, popup);
    const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, popup);
    writeFileSync('e2e-popup-result.png', Buffer.from(r.result.data, 'base64'));
    // 어두운 화면 설정에서도 확인함
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }] }, popup);
    await sleep(200);
    const d = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, popup);
    writeFileSync('e2e-popup-result-dark.png', Buffer.from(d.result.data, 'base64'));
    await light(popup);
  }

  // 팝업은 바깥을 누르면 닫힘: 다시 열면 결과가 남아 있고, '새로 검사'를 누르면 지워짐
  const again = await open(`chrome-extension://${extId}/popup.html`);
  let kept = '';
  for (let i = 0; i < 20 && !kept; i++) {
    await sleep(300);
    kept = (await evaluate(again, "document.querySelector('.result h2')?.textContent ?? ''")) ?? '';
  }
  await send('Browser.grantPermissions', { permissions: ['clipboardReadWrite', 'clipboardSanitizedWrite'] });
  await send('Page.bringToFront', {}, again);
  await evaluate(again, "[...document.querySelectorAll('button')].find(b => b.textContent === '결과 복사')?.click()");
  await sleep(300);
  const copied = (await evaluate(again, 'navigator.clipboard.readText()')) ?? '';
  if (process.env.E2E_SHOTS) {
    await light(again);
    await send('Emulation.setDeviceMetricsOverride', { width: 380, height: 600, deviceScaleFactor: 1, mobile: false }, again);
    await evaluate(again, "document.querySelector('.foot').scrollIntoView({ block: 'end' })");
    const s = await send('Page.captureScreenshot', { format: 'png' }, again);
    writeFileSync('e2e-popup-kept.png', Buffer.from(s.result.data, 'base64'));
  }
  await evaluate(again, "[...document.querySelectorAll('button')].find(b => b.textContent.trim() === '새로 검사')?.click()");
  await sleep(300);
  const forgotten = await evaluate(again, "chrome.storage.session.get('keptCheck').then((r) => !r.keptCheck)");
  check("팝업: 닫았다 열어도 결과가 남고 '새로 검사'로 지움", kept === verdict && forgotten === true, `${kept}, 지움 ${forgotten}`);
  check('결과 복사: 판정과 할 일만, 검사한 글은 빼고', copied.includes(verdict) && !copied.includes(POPUP_TEXT.slice(0, 12)), copied.split('\n')[0]);

  // 팝업의 '지금 사이트': 시험에서는 팝업도 탭이라, 지금 탭을 물으면 정해 둔 탭을 알려 주게 함
  const siteRow = async (match) => {
    const p = (t.rowPopup = await open('about:blank'));
    await send('Page.enable', {}, p);
    const source = `const q = chrome.tabs?.query?.bind(chrome.tabs); if (q) chrome.tabs.query = async () => (await q({})).filter((t) => t.id === ${match.id}).map((t) => ({ ...t, url: '${match.url}' }));`;
    await send('Page.addScriptToEvaluateOnNewDocument', { source }, p);
    await send('Page.navigate', { url: `chrome-extension://${extId}/popup.html` }, p);
    let text = '';
    for (let i = 0; i < 20 && !text; i++) {
      await sleep(300);
      // 상태를 알아보는 동안에는 주소가 없음
      text = (await evaluate(p, "document.querySelector('.site:has(.host)')?.innerText ?? ''")) ?? '';
    }
    if (process.env.E2E_SHOTS) {
      await light(p);
      await send('Emulation.setDeviceMetricsOverride', { width: 380, height: 600, deviceScaleFactor: 1, mobile: false }, p);
      const s = await send('Page.captureScreenshot', { format: 'png' }, p);
      writeFileSync(`e2e-popup-site-${match.name}.png`, Buffer.from(s.result.data, 'base64'));
    }
    return text;
  };
  const tabsNow = await evaluate(
    options,
    "chrome.tabs.query({}).then((tabs) => Promise.all(tabs.map(async (t) => ({ id: t.id, mark: await chrome.action.getTitle({ tabId: t.id }), live: await chrome.tabs.sendMessage(t.id, { type: 'ping' }).then((r) => typeof r === 'string', () => false) }))))",
  );
  const cautionTab = tabsNow.find((t) => t.mark.includes('조심하세요'));
  const plainTab = tabsNow.find((t) => !t.live);
  const clearTab = tabsNow.find((t) => t.live && !t.mark.includes('·'));
  const cautionRow = await siteRow({ id: cautionTab?.id, url: 'http://naevr-login.localhost/', name: 'caution' });
  const plainRow = await siteRow({ id: plainTab?.id, url: 'https://example.org/', name: 'plain' });
  const clearRow = await siteRow({ id: clearTab?.id, url: 'https://example.org/', name: 'clear' });
  const officialRow = await siteRow({ id: plainTab?.id, url: 'https://www.naver.com/', name: 'official' });
  check(
    "팝업: 지금 사이트 상태",
    cautionRow.includes('이 사이트를 조심하세요') && plainRow.includes('검사하지 않았습니다') && clearRow.includes('못 찾았습니다') && officialRow.includes('네이버 공식'),
    [cautionRow, plainRow, clearRow, officialRow].map((r) => r.split('\n')[0]).join(' | '),
  );

  // 뒤 시험이 이어서 씀
  Object.assign(t, { popup, siteRow });
}

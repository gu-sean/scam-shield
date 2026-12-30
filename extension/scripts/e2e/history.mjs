/** 검사 기록과 설정, 긴 주소, 확대한 팝업 */
import { writeFileSync } from 'node:fs';
import { check, sleep } from './common.mjs';

export default async function (t) {
  const { evaluate, extId, light, open, options, popup, send, site } = t;

  const history = await evaluate(popup, "chrome.storage.local.get('history').then((r) => r.history ?? [])");
  const kinds = (history ?? []).map((h) => `${h.kind}:${h.label}`);
  check(
    '검사 기록 (URL은 호스트만)',
    kinds.some((k) => k === 'url:naevr-login.localhost') && kinds.some((k) => k.startsWith('text:')),
    kinds.join(', '),
  );
  const again3 = (history ?? []).filter((h) => h.kind === 'url' && h.label === 'naevr-login.localhost' && h.risk === 'caution');
  check(
    '검사 기록: 되풀이된 사이트는 한 줄, 링크는 따로',
    again3.length === 1 && again3[0].times > 1 && kinds.includes('link:naver.com.login-check.top') && history.some((h) => h.kind === 'link' && h.label === 'bit.ly' && h.unchecked),
    `${again3.length}줄 ${again3[0]?.times}번, ${kinds.filter((k) => k.startsWith('link')).join()}`,
  );
  const pressInPopup = async (label) => {
    await evaluate(popup, `[...document.querySelectorAll('button')].find((b) => b.textContent === '${label}').click()`);
    await sleep(300);
    return evaluate(popup, "chrome.storage.local.get('history').then((r) => (r.history ?? []).length)");
  };
  await send('Page.reload', {}, popup);
  await sleep(800);
  await pressInPopup('기록');
  const detail = await evaluate(
    popup,
    `(() => {
      const d = [...document.querySelectorAll('.history details')].find((x) => x.textContent.includes('.apk'));
      const before = d.querySelector('.detail').checkVisibility();
      d.querySelector('summary').click();
      d.scrollIntoView({ block: 'center' });
      return [before, d.querySelector('.detail').checkVisibility(), d.querySelectorAll('.points li').length > 0].join();
    })()`,
  );
  if (process.env.E2E_SHOTS) {
    await light(popup);
    await send('Emulation.setDeviceMetricsOverride', { width: 380, height: 600, deviceScaleFactor: 1, mobile: false }, popup);
    const s = await send('Page.captureScreenshot', { format: 'png' }, popup);
    writeFileSync('e2e-popup-detail.png', Buffer.from(s.result.data, 'base64'));
  }
  if (process.env.E2E_SHOTS) {
    for (const [i, theme] of ['light', 'dark'].entries()) {
      await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: theme }] }, popup);
      await evaluate(popup, "[...document.querySelectorAll('.history li')].find((x) => x.textContent.includes('bit.ly')).scrollIntoView({ block: 'center' })");
      await sleep(300);
      const s = await send('Page.captureScreenshot', { format: 'png' }, popup);
      writeFileSync(`e2e-popup-kinds-${i}.png`, Buffer.from(s.result.data, 'base64'));
    }
    await light(popup);
  }
  check('검사 기록: 누르면 이유까지 펼쳐짐', detail === 'false,true,true', detail);
  const told2 = await evaluate(
    popup,
    `(() => {
      const row = (word) => [...document.querySelectorAll('.history > li')].find((x) => x.querySelector('.label').textContent.includes(word))?.textContent ?? '';
      return [row('bit.ly').includes('어디로 가는지 알 수 없습니다') && row('bit.ly').includes('짧게 줄인 주소'), row('naevr-login.localhost').includes('이미 돈이나'), !row('bit.ly').includes('이미 돈이나')].join();
    })()`,
  );
  check('검사 기록: 결과 창과 같은 말로 남고, 위험한 기록에서 피해 안내로 갈 수 있음', told2 === 'true,true,true', told2);
  // 하나만 지우고 되돌리면 원래 자리로 돌아옴
  const order = "[...document.querySelectorAll('.history > li .label')].map((x) => x.textContent).join('|')";
  const orderBefore = await evaluate(popup, order);
  await evaluate(popup, `(() => {
    const row = [...document.querySelectorAll('.history > li')].at(-3);
    row.querySelector('details').open = true;
    row.scrollIntoView({ block: 'center' });
    [...row.querySelectorAll('button')].find((b) => b.textContent === '이 기록 지우기').click();
  })()`);
  await sleep(500);
  const inView = await evaluate(popup, "(() => { const b = document.querySelector('#undo').getBoundingClientRect(); return b.top >= 0 && b.bottom <= innerHeight && document.querySelector('.history').getBoundingClientRect().top < 0; })()");
  const oneLess = await evaluate(popup, "document.querySelectorAll('.history > li').length + ' ' + document.querySelector('.undo')?.textContent + ' ' + document.activeElement?.id");
  await pressInPopup('되돌리기');
  const sameOrder = (await evaluate(popup, order)) === orderBefore;
  check('기록 하나만 지우고 되돌리기', oneLess === `${kinds.length - 1} 기록 1개를 지웠습니다되돌리기 undo` && sameOrder && inView, `${oneLess}, 순서 ${sameOrder}, 보임 ${inView}`);
  const emptied = await pressInPopup('모두 지우기');
  const restored = await pressInPopup('되돌리기');
  check('기록 지우고 되돌리기', emptied === 0 && restored === kinds.length, `${kinds.length}→${emptied}→${restored}`);
  // 누른 버튼이 사라져도 키보드 초점은 가까운 곳에 남음
  const keptFocus = await evaluate(popup, 'document.activeElement?.id');
  const trusting = await open('about:blank');
  await send('Page.navigate', { url: `chrome-extension://${extId}/popup.html` }, trusting);
  await sleep(700);
  const allowedBefore = await evaluate(
    trusting,
    `(async () => {
      const { settings } = await chrome.storage.local.get('settings');
      await chrome.storage.local.set({ settings: { ...settings, allowlist: ['a.example', 'b.example'] } });
      return settings?.allowlist ?? [];
    })()`,
  );
  await send('Page.reload', {}, trusting);
  await sleep(900);
  const trail = await evaluate(
    trusting,
    `(async () => {
      const wait = () => new Promise((r) => setTimeout(r, 400));
      document.getElementById('tab-settings').click();
      await wait();
      const out = [];
      for (const host of ['a.example', 'b.example']) {
        const b = document.querySelector('[aria-label="' + host + ' 해제"]');
        b.focus();
        b.click();
        await wait();
        out.push(document.activeElement.getAttribute('aria-label') ?? document.activeElement.id);
      }
      const { settings } = await chrome.storage.local.get('settings');
      await chrome.storage.local.set({ settings: { ...settings, allowlist: ${JSON.stringify(allowedBefore)} } });
      return out.join();
    })()`,
  );
  // 긴 주소도 사이트의 진짜 이름은 잘리지 않음 (앞부분만 보이면 네이버로 읽힘)
  const longName = 'www.naver.com.customer-verification-center.account-check.example-shop.co.kr';
  await evaluate(
    trusting,
    `chrome.storage.local.get('settings').then(({ settings }) => chrome.storage.local.set({ settings: { ...settings, allowlist: ['${longName}'] } }))`,
  );
  await send('Page.reload', {}, trusting);
  await sleep(900);
  await evaluate(trusting, "document.getElementById('tab-settings').click()");
  await sleep(300);
  const whole = await evaluate(
    trusting,
    `(() => {
      const row = document.querySelector('#panel-settings .host-line');
      const [front, name] = row.children;
      const inside = name.getBoundingClientRect().right <= row.getBoundingClientRect().right + 1;
      return [name.textContent, name.scrollWidth <= name.clientWidth + 1 && inside, front.scrollWidth > front.clientWidth, row.textContent === '${longName}'].join();
    })()`,
  );
  check('긴 주소: 앞부분만 줄이고 진짜 이름은 남김', whole === 'example-shop.co.kr,true,true,true', whole);
  await evaluate(
    trusting,
    `chrome.storage.local.get('settings').then(({ settings }) => chrome.storage.local.set({ settings: { ...settings, allowlist: ${JSON.stringify(allowedBefore)} } }))`,
  );
  // 실제 팝업: 확대해서 쓰면 크롬이 600px보다 낮게 띄움. 머리는 남고 내용만 스크롤돼야 함
  const trustingId = await evaluate(trusting, 'chrome.tabs.getCurrent().then((t) => t.id)');
  await evaluate(options, `chrome.tabs.setZoom(${trustingId}, 1.5)`);
  const seen = (await send('Target.getTargets')).result.targetInfos.map((t) => t.targetId);
  await evaluate(options, 'chrome.windows.getAll().then((w) => chrome.action.openPopup({ windowId: w[0].id })).catch(() => {})');
  let real;
  for (let i = 0; i < 20 && !real; i++) {
    await sleep(250);
    real = (await send('Target.getTargets')).result.targetInfos.find((t) => !seen.includes(t.targetId) && t.url.endsWith('/popup.html'));
  }
  let room = '팝업이 열리지 않음';
  if (real) {
    const { result: joined } = await send('Target.attachToTarget', { targetId: real.targetId, flatten: true });
    for (let i = 0; i < 20 && !room.startsWith('true,true'); i++) {
      await sleep(250);
      room = await evaluate(
        joined.sessionId,
        `(() => {
          const page = document.documentElement;
          const panel = document.querySelector('.view:not([hidden])');
          return [page.scrollHeight <= innerHeight + 1 && page.scrollWidth <= innerWidth, panel?.clientHeight > 150, innerWidth, innerHeight].join();
        })()`,
      ) ?? '';
    }
    await send('Target.closeTarget', { targetId: real.targetId });
  }
  await evaluate(options, `chrome.tabs.setZoom(${trustingId}, 1)`);
  check('확대한 팝업: 스크롤이 한 겹', room.startsWith('true,true'), room);
  // 서버는 주소를 2,048자까지 받음. 뒤에 긴 꼬리를 붙인 가짜 사이트도 검사돼야 함
  const tail = await evaluate(
    options,
    "chrome.runtime.sendMessage({ type: 'check-url', url: 'http://naevr.com/?q=' + 'a'.repeat(4000), localSignals: [] }).then((r) => `${r.ok} ${r.data?.risk ?? r.error}`)",
  );
  check('아주 긴 주소도 서버가 검사함', /^true (caution|high)$/.test(tail), tail);
  check('버튼이 사라져도 키보드 초점이 남음', keptFocus === 'tab-history' && trail === 'b.example 해제,tab-settings', `${keptFocus} ${trail}`);
  if (process.env.E2E_SHOTS) {
    // 화면 확인용: 팝업의 세 화면
    await send('Page.reload', {}, popup);
    await sleep(800);
    await send('Emulation.setDeviceMetricsOverride', { width: 380, height: 600, deviceScaleFactor: 1, mobile: false }, popup);
    for (const tab of ['check', 'history', 'settings']) {
      await evaluate(popup, `document.getElementById('tab-${tab}')?.click()`);
      await sleep(100);
      const p = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, popup);
      writeFileSync(`e2e-popup-${tab}.png`, Buffer.from(p.result.data, 'base64'));
    }

    // 디자인 확인용: 안전한 메시지 결과를 큰 글씨 모드로
    await evaluate(popup, "chrome.storage.local.get('settings').then((r) => chrome.storage.local.set({ settings: { ...r.settings, largeText: true } }))");
    await send('Page.reload', {}, popup);
    await sleep(800);
    await evaluate(
      popup,
      `(() => {
        const ta = document.querySelector('textarea');
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(ta, '엄마 오늘 저녁 7시에 들어갈게 밥 먹고 갈게');
        ta.dispatchEvent(new Event('input', { bubbles: true }));
      })()`,
    );
    await sleep(300);
    await evaluate(popup, "[...document.querySelectorAll('button')].find(b => b.textContent.includes('사기인지 검사')).click()");
    for (let i = 0; i < 30; i++) {
      await sleep(500);
      if (await evaluate(popup, "!!document.querySelector('.result h2')")) break;
    }
    const big = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, popup);
    writeFileSync('e2e-popup-large-low.png', Buffer.from(big.result.data, 'base64'));

    // 어두운 화면의 경고창
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }] }, site);
    await sleep(200);
    const wd = await send('Page.captureScreenshot', { format: 'png' }, site);
    writeFileSync('e2e-warning-dark.png', Buffer.from(wd.result.data, 'base64'));
  }
}

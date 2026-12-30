/** 판단하지 못한 글과 사이트 상태 표시, 방해하는 페이지 */
import { writeFileSync } from 'node:fs';
import { PAGE_PORT, check, sleep } from './common.mjs';

export default async function (t) {
  const {
    bg, evaluate, extId, light, member, memberId, open, options, pasteLink, pressInWindow, send, siteRow,
    windowOpen, windowSoon, windowText,
  } = t;

  // 판단하지 못한 글: 초록색 '못 찾았습니다'이나 0점으로 보여 주지 않음 (팝업, 페이지 위 창, 기록)
  const undecided = await pasteLink('급하게 돈 좀 빌려줄 수 있어?', 'undecided');
  await evaluate(bg, `chrome.contextMenus.onClicked.dispatch({ menuItemId: 'scam-shield-check-selection', selectionText: '급하게 돈 좀 빌려줄 수 있어?' }, { id: ${memberId} })`);
  let undecidedWindow = '';
  for (let i = 0; i < 30 && !undecidedWindow.includes('확인이 필요합니다'); i++) {
    await sleep(300);
    undecidedWindow = await windowText(member);
  }
  const noted = await evaluate(options, "chrome.storage.local.get().then((all) => JSON.stringify(all).includes('\"unchecked\":true'))");
  const calm = /못 찾았습니다|\/100/;
  check(
    "판단하지 못한 글: '확인이 필요합니다'",
    undecided.includes('확인이 필요합니다') && undecidedWindow.includes('확인이 필요합니다') && !calm.test(undecided) && !calm.test(undecidedWindow) && noted,
    `${undecided.split('\n')[0]}, ${undecidedWindow.slice(0, 40)}, ${noted}`,
  );

  // 팝업의 '지금 사이트' 버튼: 꺼짐 → 켜기 → 새로고침 → 검사 끝 → 신고
  const setSettings = (patch) =>
    evaluate(options, `chrome.storage.local.get('settings').then((r) => chrome.storage.local.set({ settings: { ...r.settings, ...${JSON.stringify(patch)} } }))`);
  await setSettings({ autoCheck: false });
  await send('Page.reload', {}, member);
  await sleep(700);
  const act = await open('about:blank');
  await send('Page.enable', {}, act);
  const onlyMember = `const q = chrome.tabs?.query?.bind(chrome.tabs); if (q) chrome.tabs.query = async () => (await q({})).filter((t) => t.id === ${memberId}).map((t) => ({ ...t, url: 'https://flower-shop.example/' }));`;
  await send('Page.addScriptToEvaluateOnNewDocument', { source: onlyMember }, act);
  await evaluate(options, 'chrome.storage.session.clear()');
  await send('Page.navigate', { url: `chrome-extension://${extId}/popup.html` }, act);
  const siteSays = async (words) => {
    let text = '';
    for (let i = 0; i < 25 && !text.includes(words); i++) {
      await sleep(200);
      text = (await evaluate(act, "document.querySelector('.site')?.innerText ?? ''")) ?? '';
    }
    if (process.env.E2E_SHOTS) {
      await light(act);
      await send('Emulation.setDeviceMetricsOverride', { width: 380, height: 600, deviceScaleFactor: 1, mobile: false }, act);
      const s = await send('Page.captureScreenshot', { format: 'png' }, act);
      writeFileSync(`e2e-popup-act-${steps.length}.png`, Buffer.from(s.result.data, 'base64'));
    }
    steps.push(text.includes(words));
  };
  const steps = [];
  const pressSite = (label) =>
    evaluate(act, `[...document.querySelectorAll('.site button')].find((b) => b.textContent === '${label}')?.click()`);
  await siteSays('꺼져 있습니다');
  await pressSite('경고 켜기');
  await siteSays('아직 검사하지 않았습니다'); // 껐을 때 연 페이지를 '문제 없음'으로 보여 주면 안 됨
  await pressSite('새로고침');
  await siteSays('못 찾았습니다');
  await pressSite('사기 사이트 같아요');
  await siteSays('신고');
  check('팝업: 지금 사이트에서 경고 켜기·새로고침·신고', steps.every(Boolean), steps.join(', '));

  // 경고를 닫고 다른 곳에 갔다가 뒤로 가기로 돌아와도 위험 표시가 남고, 팝업에서 이유를 다시 볼 수 있음
  const before = await evaluate(options, 'chrome.tabs.query({}).then((ts) => ts.map((t) => t.id))');
  const visited = await open(`http://naevr-login.localhost:${PAGE_PORT}/`);
  for (let i = 0; i < 25 && !(await windowOpen(visited)); i++) await sleep(300);
  await pressInWindow(visited, ''); // ×
  const visitedId = await evaluate(options, `chrome.tabs.query({}).then((ts) => ts.map((t) => t.id).find((id) => !${JSON.stringify(before)}.includes(id)))`);
  await evaluate(visited, `window.kept = true; location.href = 'http://127.0.0.1:${PAGE_PORT}/capture'`);
  await sleep(1200);
  await evaluate(visited, 'history.back()');
  await sleep(1200);
  let badge = '';
  let looks = 0;
  for (; looks < 20 && badge !== '!'; looks++) {
    if (looks) await sleep(250);
    badge = await evaluate(options, `chrome.action.getBadgeText({ tabId: ${visitedId} })`);
  }
  const cached = await evaluate(visited, 'window.kept === true');
  check('뒤로 가기로 돌아와도 위험 표시', badge === '!', `화면을 그대로 되살림 ${cached}, ${looks}번째에 확인`);
  const backRow = await siteRow({ id: visitedId, url: 'http://naevr-login.localhost/', name: 'back' });
  await evaluate(t.rowPopup, "window.close = () => {}; [...document.querySelectorAll('.site button')].find((b) => b.textContent === '경고 다시 보기')?.click()");
  const reshown = await windowSoon(visited);
  check('팝업의 경고 다시 보기: 닫은 경고를 다시 띄움', backRow.includes('이 사이트를 조심하세요') && reshown, `${backRow.split('\n')[0]}, ${reshown}`);

  // 앞부분을 진짜처럼 꾸민 주소: 진짜 이름만 강조함
  const longHost = await open(`http://naver.com.login-check.localhost:${PAGE_PORT}/`);
  await light(longHost);
  for (let i = 0; i < 25 && !(await windowOpen(longHost)); i++) await sleep(400);
  await sleep(400);
  const { result: tree } = await send('DOM.getDocument', { depth: -1, pierce: true }, longHost);
  const words = (n) => (n.nodeValue ?? '') + (n.children ?? []).map(words).join('');
  const strong = (n) =>
    n.nodeName === 'B' && n.attributes?.includes('now')
      ? words(n)
      : [...(n.children ?? []), ...(n.shadowRoots ?? [])].reduce((hit, c) => hit ?? strong(c), undefined);
  check('가짜 주소: 사이트의 진짜 이름만 강조', strong(tree.root) === `login-check.localhost:${PAGE_PORT}`, strong(tree.root));
  if (process.env.E2E_SHOTS) {
    await send('Emulation.setDeviceMetricsOverride', { width: 560, height: 560, deviceScaleFactor: 1, mobile: false }, longHost);
    const s = await send('Page.captureScreenshot', { format: 'png' }, longHost);
    writeFileSync('e2e-long-host.png', Buffer.from(s.result.data, 'base64'));
  }

  // 방해하는 페이지에서도 경고창이 맨 위에 보이고 눌려야 함
  for (const [level, url, x, y] of [
    ['주의', `http://naevr-login.localhost:${PAGE_PORT}/hostile`, 1000, 60],
    ['높음', `http://flower-shop.localhost:${PAGE_PORT}/files/naver/hostile`, 640, 400],
  ]) {
    const bad = await open(url);
    await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false }, bad);
    await light(bad);
    for (let i = 0; i < 25 && !(await windowOpen(bad)); i++) await sleep(300);
    await sleep(2600); // 페이지가 경고창을 지우고 다시 덮은 뒤
    const onTop = await evaluate(bad, `document.elementFromPoint(${x}, ${y})?.id ?? ''`);
    if (process.env.E2E_SHOTS) {
      const s = await send('Page.captureScreenshot', { format: 'png' }, bad);
      writeFileSync(`e2e-hostile-${level === '높음' ? 'high' : 'caution'}.png`, Buffer.from(s.result.data, 'base64'));
    }
    for (const type of ['rawKeyDown', 'keyUp']) {
      await send('Input.dispatchKeyEvent', { type, key: 'Escape', code: 'Escape', windowsVirtualKeyCode: 27 }, bad);
    }
    await sleep(900);
    const closed = !(await windowOpen(bad));
    check(`방해하는 페이지: '${level}' 경고가 맨 위에 보이고, 닫으면 다시 뜨지 않음`, onTop === 'scam-shield-root' && closed, `맨 위 ${onTop || '없음'}, 닫힘 ${closed}`);
  }

  // 거래 버튼: 설정에서 끄면 나오지 않음
  await setSettings({ tradeButton: false });
  const quiet = await open(`http://listing.localhost:${PAGE_PORT}/products/2`);
  await sleep(1500);
  const hiddenTrade = await evaluate(quiet, "!document.getElementById('scam-shield-trade')");
  await setSettings({ tradeButton: true });
  check('거래 검사 버튼: 설정에서 끄면 나오지 않음', hiddenTrade === true);
}

/** 느리거나 끊긴 연결, 보안 정책이 엄격한 페이지, 확장 업데이트 */
import { writeFileSync } from 'node:fs';
import { EXT, PAGE_PORT, RULES_ONLY, check, sleep } from './common.mjs';

export default async function (t) {
  const { bg, evaluate, extId, light, open, options, pressInWindow, send, windowOpen, windowText } = t;

  // 연결이 끊긴 상황: 까닭을 알려 주고, 다시 이어지면 고르지 않고 다시 시도할 수 있음
  const { targetInfos } = (await send('Target.getTargets')).result;
  const worker = targetInfos.find((t) => t.type === 'service_worker' && t.url.includes(extId));
  const { result: attached } = await send('Target.attachToTarget', { targetId: worker?.targetId, flatten: true });
  const offline = (on) =>
    send('Network.emulateNetworkConditions', { offline: on, latency: 0, downloadThroughput: -1, uploadThroughput: -1 }, attached.sessionId);
  await send('Network.enable', {}, attached.sessionId);
  await offline(true);
  const cut = await open(`chrome-extension://${extId}/file.html`);
  await sleep(600);
  // 점선 칸 밖(화면 제목)에 놓아도 받음
  const caught = await evaluate(
    cut,
    `(() => {
      const dt = new DataTransfer();
      dt.items.add(new File(['회의는 3시입니다'], '회의록.txt'));
      const e = new DragEvent('drop', { bubbles: true, cancelable: true, dataTransfer: dt });
      document.querySelector('h1').dispatchEvent(e);
      return e.defaultPrevented;
    })()`,
  );
  await sleep(900);
  const cutText = await evaluate(cut, "document.querySelector('.alert.error')?.textContent ?? ''");
  if (process.env.E2E_SHOTS) {
    await light(cut);
    await send('Emulation.setDeviceMetricsOverride', { width: 760, height: 600, deviceScaleFactor: 1, mobile: false }, cut);
    const s = await send('Page.captureScreenshot', { format: 'png' }, cut);
    writeFileSync('e2e-offline.png', Buffer.from(s.result.data, 'base64'));
  }
  await offline(false);
  await evaluate(cut, "document.querySelector('.retry')?.click()");
  let recovered;
  for (let i = 0; i < 20 && !recovered; i++) {
    await sleep(300);
    recovered = await evaluate(cut, "document.querySelector('.result h2')?.textContent");
  }
  check('파일 검사: 점선 칸 밖에 놓아도 받음', caught === true);
  check('연결이 끊기면 까닭을 알리고 다시 시도할 수 있음', /연결/.test(cutText) && Boolean(recovered), `${cutText} → ${recovered}`);

  // 서버가 느린 상황(답까지 6초): 로컬 규칙으로 먼저 경고하고, 답이 온 뒤에도 경고가 하나 남음
  await send('Network.emulateNetworkConditions', { offline: false, latency: 6000, downloadThroughput: -1, uploadThroughput: -1 }, attached.sessionId);
  const slowSite = await open(`http://naevr-login.localhost:${PAGE_PORT}/`);
  const began = Date.now();
  while (Date.now() - began < 9000 && !(await windowOpen(slowSite))) await sleep(200);
  const waited = Date.now() - began;
  await sleep(Math.max(0, 8500 - waited));
  const still = await windowOpen(slowSite);
  await pressInWindow(slowSite, ''); // ×
  await offline(false);
  check('서버가 느려도 먼저 경고', waited < 5000 && still && !(await windowOpen(slowSite)), `${(waited / 1000).toFixed(1)}초, ${still}`);

  // 페이지에 확장이 붙어 우클릭 검사 창을 띄울 수 있을 때까지 기다림. PC가 바쁘면 정해 둔 시간으로는 모자람
  const lastTabReady = async () => {
    const id = await evaluate(options, 'chrome.tabs.query({}).then((ts) => Math.max(...ts.map((t) => t.id)))');
    for (let i = 0; i < 60; i++) {
      if (await evaluate(options, `chrome.tabs.sendMessage(${id}, { type: 'ready?' }).then(() => true, (e) => !/Receiving end/.test(e.message))`)) break;
      await sleep(200);
    }
    return id;
  };

  const strictSeen = [];
  for (const path of ['/strict/page', '/strict/frames']) {
    const tab = await open(`http://flower-shop.localhost:${PAGE_PORT}${path}`);
    const tabId = await lastTabReady();
    await evaluate(bg, `chrome.contextMenus.onClicked.dispatch({ menuItemId: 'scam-shield-check-selection', selectionText: '엄마 나 폰 고장나서 친구 폰으로 연락해. 급하게 100만 원만 이 계좌로 보내줘' }, { id: ${tabId} })`);
    let said = '';
    for (let i = 0; i < 40 && !said.includes('위험 점수'); i++) {
      await sleep(300);
      said = await windowText(tab);
    }
    // 글만 있고 모양이 빠지지 않았는지: 창이 화면에 떠 있고 제목 줄이 위험 색임
    const { result } = await send('DOM.getDocument', { depth: -1, pierce: true }, tab);
    const find = (n) =>
      (n.attributes ?? []).some((a) => a.startsWith('window result tone')) ? n : [...(n.children ?? []), ...(n.shadowRoots ?? [])].reduce((hit, c) => hit ?? find(c), undefined);
    const box = find(result.root);
    let look = '';
    if (box) {
      const { result: node } = await send('DOM.resolveNode', { backendNodeId: box.backendNodeId }, tab);
      const fn = "function () { const r = this.getBoundingClientRect(); const s = getComputedStyle(this.querySelector('.head')); return [r.width > 250 && r.height > 150 && r.top >= 0 && r.right <= innerWidth, s.backgroundColor, !!this.querySelector('svg')].join(' '); }";
      look = (await send('Runtime.callFunctionOn', { objectId: node.object.objectId, functionDeclaration: fn, returnByValue: true }, tab)).result.result.value;
    }
    if (process.env.E2E_SHOTS) {
      const s = await send('Page.captureScreenshot', { format: 'png' }, tab);
      writeFileSync(`e2e-strict-${strictSeen.length}.png`, Buffer.from(s.result.data, 'base64'));
    }
    strictSeen.push(`${path} ${said.includes('위험 점수')} ${look}`);
  }
  check('우클릭 검사: 보안 정책이 엄격한 페이지와 틀로 나뉜 페이지', strictSeen.every((s) => / true true rgb\((?!0, 0, 0)/.test(s) && s.endsWith('true')), strictSeen.join(' | '));

  // 연결이 끊긴 채 우클릭 검사: 오류 창의 '다시 검사'로 이어서 결과를 봄
  const redo = await open(`http://flower-shop.localhost:${PAGE_PORT}/`);
  const redoId = await lastTabReady();
  const redoSays = async (word) => {
    let said = '';
    for (let i = 0; i < 40 && !said.includes(word); i++) {
      await sleep(300);
      said = await windowText(redo);
    }
    return said.includes(word);
  };
  await offline(true);
  await evaluate(bg, `chrome.contextMenus.onClicked.dispatch({ menuItemId: 'scam-shield-check-selection', selectionText: '엄마 나 폰 고장나서 친구 폰으로 연락해. 급하게 100만 원만 이 계좌로 보내줘' }, { id: ${redoId} })`);
  const redoFailed = await redoSays('다시 검사');
  await offline(false);
  await pressInWindow(redo, '다시 검사');
  const redone = await redoSays('위험 점수');
  check('우클릭 검사: 연결이 끊기면 다시 검사할 수 있음', redoFailed && redone, `${redoFailed}, ${redone}`);

  const lateShop = await open(`http://listing.localhost:${PAGE_PORT}/products/3`);
  let latePressed = false;
  for (let i = 0; i < 20 && !latePressed; i++) {
    await sleep(200);
    latePressed = await pressInWindow(lateShop, '이 거래 검사');
  }
  const early = await evaluate(lateShop, "document.querySelector('main').innerText.includes('추천')");
  const tradeBusy = (await windowText(lateShop)).includes('결과가 나올 때까지 돈을 보내지 마세요');
  let lateText = '';
  for (let i = 0; i < 40 && !/확인이 필요|위험 점수|못했습니다/.test(lateText); i++) {
    await sleep(300);
    lateText = await windowText(lateShop);
  }
  check('거래 검사: 앞 화면의 다른 상품 대신 늦게 뜨는 글을 읽고, AI 모델만 의심한 판매 글은 경고하지 않음', early && lateText.includes('확인이 필요합니다') && (RULES_ONLY || lateText.includes('안전결제')), `${early} ${lateText.slice(0, 120)}`);

  check('거래 검사: 답을 기다리는 동안 검사 중 창', tradeBusy);
  // 화면을 새로 부르지 않고 다른 글로 옮기면 앞 글의 결과가 새 글 위에 남지 않음. 검사 도중에 옮겨도 같음
  await evaluate(lateShop, "history.pushState(null, '', '/products/4')");
  for (let i = 0; i < 15 && (await windowOpen(lateShop)); i++) await sleep(300);
  const cleared = !(await windowOpen(lateShop));
  await evaluate(lateShop, "document.querySelector('main').innerText = ''");
  let movedPressed = false;
  for (let i = 0; i < 20 && !movedPressed; i++) {
    await sleep(200);
    movedPressed = await pressInWindow(lateShop, '이 거래 검사');
  }
  const busyAgain = await windowOpen(lateShop);
  await evaluate(lateShop, "history.pushState(null, '', '/products/5'); document.querySelector('main').innerText = '자전거 팝니다 50,000원 직거래'");
  await sleep(3500);
  check('거래 검사: 다른 글로 옮기면 앞 글의 결과가 남지 않음', cleared && busyAgain && !(await windowOpen(lateShop)), `${cleared} ${busyAgain}`);

  // 확장이 업데이트된 뒤 열려 있던 탭: 눌러도 답이 없지 않고 새로고침하라고 알림. 확장을 다시 켜므로 맨 끝에 둠
  const oldShop = await open(`http://listing.localhost:${PAGE_PORT}/products/2`);
  const oldSite = await open(`http://naevr-login.localhost:${PAGE_PORT}/`);
  for (let i = 0; i < 25 && !((await windowOpen(oldSite)) && (await evaluate(oldShop, "!!document.getElementById('scam-shield-trade')"))); i++) await sleep(300);
  await sleep(300);
  await send('Extensions.loadUnpacked', { path: EXT }); // 같은 자리에 다시 올리면 업데이트와 같음
  await sleep(2000);
  await pressInWindow(oldShop, '이 거래 검사');
  if (process.env.E2E_SHOTS) {
    await light(oldShop);
    await sleep(300);
    const s = await send('Page.captureScreenshot', { format: 'png' }, oldShop);
    writeFileSync('e2e-stale.png', Buffer.from(s.result.data, 'base64'));
  }
  await pressInWindow(oldSite, '잘못된 경고예요');
  const reported = await pressInWindow(oldSite, '새로고침한 뒤 신고하세요');
  await pressInWindow(oldSite, '이 사이트 믿기');
  await pressInWindow(oldSite, '믿고 경고 끄기');
  await evaluate(oldShop, 'window.old = true');
  const told = [await pressInWindow(oldShop, '이 페이지 새로고침'), reported, await pressInWindow(oldSite, '이 페이지 새로고침')];
  let fresh = false;
  for (let i = 0; i < 25 && !fresh; i++) {
    await sleep(300);
    fresh = await evaluate(oldShop, "!window.old && !!document.getElementById('scam-shield-trade')").catch(() => false);
  }
  check('확장이 업데이트된 탭: 새로고침을 알리고 다시 됨', told.every(Boolean) && fresh, `${told}, ${fresh}`);
}

/** 중고거래 글의 검사 버튼과 결과 창 */
import { writeFileSync } from 'node:fs';
import { PAGE_PORT, check, sleep } from './common.mjs';

export default async function (t) {
  const { evaluate, light, open, pressInWindow, send, windowSoon } = t;

  // 중고거래 게시글: 오른쪽 아래 "이 거래 검사" 버튼을 누르면 결과 창이 뜸
  // 실제 장터 도메인을 이 컴퓨터로 돌리면 크롬이 막으므로, VITE_E2E=1 빌드에만 있는 시험용 장터 주소를 씀
  const listing = await open(`http://listing.localhost:${PAGE_PORT}/products/123456789`);
  let tradeButton = false;
  for (let i = 0; i < 20 && !tradeButton; i++) {
    await sleep(500);
    tradeButton = await evaluate(listing, "!!document.getElementById('scam-shield-trade')");
  }
  check('중고거래 게시글에 검사 버튼', tradeButton, tradeButton ? '' : await evaluate(listing, 'location.href + " | " + document.title'));
  await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false }, listing);
  for (const type of ['mousePressed', 'mouseReleased']) {
    // 버튼은 닫힌 shadow DOM 안에 있어 좌표로 누름 (오른쪽 16px, 숨기기 버튼 32px 왼쪽,
    // 바닥에서 88px 위: 장터의 '구매하기' 막대를 가리지 않게 올림, lib/view/ui.ts TRADE_STYLE)
    await send('Input.dispatchMouseEvent', { type, x: 1180, y: 800 - 88 - 18, button: 'left', clickCount: 1 }, listing);
  }
  let tradeResult = false;
  for (let i = 0; i < 30 && !tradeResult; i++) {
    await sleep(500);
    tradeResult = await evaluate(listing, "!!document.getElementById('scam-shield-root')");
  }
  check('버튼을 누르면 결과 창', tradeResult);
  if (process.env.E2E_SHOTS) {
    await light(listing);
    await sleep(400);
    const t = await send('Page.captureScreenshot', { format: 'png' }, listing);
    writeFileSync('e2e-trade.png', Buffer.from(t.result.data, 'base64'));
    // 낮은 화면에서 결과를 끝까지 내려도 판정과 닫기가 보이는지
    await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 400, deviceScaleFactor: 1, mobile: false }, listing);
    await send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: 1100, y: 250, deltaX: 0, deltaY: 600 }, listing);
    await sleep(400);
    const low = await send('Page.captureScreenshot', { format: 'png' }, listing);
    writeFileSync('e2e-trade-scrolled.png', Buffer.from(low.result.data, 'base64'));
  }

  // 400%로 확대한 화면(320×180)에서도 휠로 결과 끝까지 내려갈 수 있음
  await send('Emulation.setDeviceMetricsOverride', { width: 320, height: 180, deviceScaleFactor: 1, mobile: false }, listing);
  let reached = '';
  for (let i = 0; i < 25 && !reached.startsWith('true,true'); i++) {
    await send('Input.dispatchMouseEvent', { type: 'mouseWheel', x: 150, y: 90, deltaX: 0, deltaY: 1500 }, listing);
    await sleep(300);
    const { result: tree } = await send('DOM.getDocument', { depth: -1, pierce: true }, listing);
    const bodyNode = (n) =>
      n.attributes?.some((v) => v.split(' ').includes('body')) && n.nodeName === 'DIV'
        ? n
        : [...(n.children ?? []), ...(n.shadowRoots ?? [])].reduce((hit, c) => hit ?? bodyNode(c), undefined);
    const found = bodyNode(tree.root);
    if (!found) continue;
    const { result: node } = await send('DOM.resolveNode', { backendNodeId: found.backendNodeId }, listing);
    const { result: out } = await send(
      'Runtime.callFunctionOn',
      {
        objectId: node.object.objectId,
        returnByValue: true,
        functionDeclaration:
          'function () { const w = this.parentElement; return [w.scrollTop > 100, this.lastElementChild.getBoundingClientRect().bottom <= innerHeight, w.scrollTop, w.scrollHeight].join(); }',
      },
      listing,
    );
    reached = out.result?.value ?? '';
  }
  check('아주 크게 확대해도 결과 끝까지 스크롤', reached.startsWith('true,true'), reached);
  await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false }, listing);

  // 결과 창에서 피해 대처 화면으로: 중고거래 순서가 먼저 보임. 먼저 뜬 '검사 중' 창이 결과로 바뀔 때까지 누름
  for (let i = 0; i < 30 && !(await pressInWindow(listing, '이미 돈이나 정보를 보냈어요')); i++) await sleep(300);
  let opened = [];
  const helpOpen = () => opened.some((u) => u.endsWith('/help.html#trade') && u.startsWith('chrome-extension://'));
  for (let i = 0; i < 20 && !helpOpen(); i++) {
    await sleep(300);
    opened = (await send('Target.getTargets')).result.targetInfos.map((t) => t.url);
  }
  check('결과 창 → 피해 대처 화면', helpOpen(), helpOpen() ? '' : opened.join(' '));

  // 키보드로 쓰는 사람: 결과를 닫으면 누르던 버튼으로 돌아와 Enter로 다시 검사할 수 있음
  const press = async (key, code, text) => {
    for (const type of ['keyDown', 'keyUp'])
      await send('Input.dispatchKeyEvent', { type, key, code: key, windowsVirtualKeyCode: code, ...(text && type === 'keyDown' ? { text } : {}) }, listing);
    await sleep(300);
  };
  await press('Escape', 27);
  const backOn = await evaluate(listing, 'document.activeElement?.id');
  await press('Enter', 13, '\r');
  const recheck = await windowSoon(listing);
  check('거래 검사: 결과를 닫으면 버튼으로 초점이 돌아와 다시 검사할 수 있음', backOn === 'scam-shield-trade' && recheck, `${backOn} ${recheck}`);
}

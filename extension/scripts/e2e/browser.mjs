/** 크롬에 붙어 확장을 올리고, 시험이 쓰는 도구를 만듦 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { API, CHROME, EXT, PORT, check, sleep } from './common.mjs';

export async function connect() {
  // 출시용 빌드로 시험하면 시험 검사와 의견이 운영 서버로 감
  if (!readFileSync(join(EXT, 'manifest.json'), 'utf-8').includes(new URL(API).hostname))
    throw new Error(`시험용 빌드가 아닙니다. VITE_E2E=1 VITE_API_BASE=${API} 로 다시 빌드하세요`);
  let apiUp = false;
  for (let i = 0; i < 40 && !apiUp; i++) {
    apiUp = await fetch(`${API}/health`).then((r) => r.ok).catch(() => false);
    if (!apiUp) await sleep(500);
  }
  if (!apiUp) throw new Error(`API 서버(${API})가 응답하지 않습니다`);

  // CI 러너는 처음 뜰 때 10초 넘게 걸리기도 하므로 30초까지 기다림
  let version;
  for (let i = 0; i < 120 && !version?.webSocketDebuggerUrl; i++) {
    version = await fetch(`http://127.0.0.1:${PORT}/json/version`).then((r) => r.json()).catch(() => undefined);
    if (!version?.webSocketDebuggerUrl) await sleep(250);
  }
  if (!version?.webSocketDebuggerUrl) throw new Error(`브라우저가 30초 안에 뜨지 않았습니다: ${CHROME}`);
  const ws = new WebSocket(version.webSocketDebuggerUrl);
  await new Promise((r) => ws.addEventListener('open', r));
  let seq = 0;
  const waiting = new Map();
  ws.addEventListener('message', (e) => {
    const m = JSON.parse(e.data);
    if (m.id && waiting.has(m.id)) {
      waiting.get(m.id)(m);
      waiting.delete(m.id);
    }
  });
  const post = (method, params, sessionId) =>
    new Promise((r) => {
      const id = ++seq;
      waiting.set(id, r);
      ws.send(JSON.stringify({ id, method, params, sessionId }));
    });
  const send = async (method, params = {}, sessionId) => {
    // 뒤에 가려진 탭은 새로 그리지 않아 화면 찍기가 끝나지 않을 때가 있음
    if (method === 'Page.captureScreenshot') await post('Page.bringToFront', {}, sessionId);
    return post(method, params, sessionId);
  };
  const open = async (url) => {
    const { result } = await send('Target.createTarget', { url });
    const { result: a } = await send('Target.attachToTarget', { targetId: result.targetId, flatten: true });
    return a.sessionId;
  };
  // 화면 사진은 밝은 화면으로 찍음 (어두운 화면은 팝업 결과만 따로 찍음)
  const light = (session) =>
    send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'light' }] }, session);
  const evaluate = async (session, expression) =>
    (await send('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true }, session)).result?.result
      ?.value;

  // 페이지 위 창은 닫힌 shadow DOM이라 개발자 도구 명령으로 버튼을 찾아 누름
  const pressInWindow = async (session, label) => {
    const { result } = await send('DOM.getDocument', { depth: -1, pierce: true }, session);
    const textOf = (n) => (n.nodeValue ?? '') + (n.children ?? []).map(textOf).join('');
    const find = (n) =>
      n.nodeName === 'BUTTON' && textOf(n) === label
        ? n
        : [...(n.children ?? []), ...(n.shadowRoots ?? [])].reduce((hit, c) => hit ?? find(c), undefined);
    const button = find(result.root);
    if (!button) return false;
    const { result: node } = await send('DOM.resolveNode', { backendNodeId: button.backendNodeId }, session);
    await send(
      'Runtime.callFunctionOn',
      { objectId: node.object.objectId, functionDeclaration: 'function () { this.click(); }' },
      session,
    );
    await sleep(300);
    return true;
  };
  /** 컴퓨터가 바쁘면 늦게 뜨므로 정해진 시간 대신 뜰 때까지(6초) 기다림 */
  const windowSoon = async (session) => {
    for (let i = 0; i < 20 && !(await windowOpen(session)); i++) await sleep(300);
    return windowOpen(session);
  };
  /** 페이지 위 창의 글. 닫힌 Shadow DOM이라 디버거로 읽음 */
  const windowText = async (session) => {
    const { result } = await send('DOM.getDocument', { depth: -1, pierce: true }, session);
    const out = [];
    const walk = (n, inside) => {
      if (n.nodeName === 'STYLE') return;
      if (inside && n.nodeValue?.trim()) out.push(n.nodeValue.trim());
      for (const c of n.children ?? []) walk(c, inside);
      for (const c of n.shadowRoots ?? []) walk(c, true);
    };
    walk(result.root, false);
    return out.join(' ');
  };
  // 조건이 맞을 때까지 기다리고 마지막 값을 돌려줌. PC가 바쁘면 정해 둔 시간으로는 모자람
  const until = async (read, good, tries = 40) => {
    let value = await read();
    for (let i = 0; i < tries && !good(value); i++) {
      await sleep(250);
      value = await read();
    }
    return value;
  };
  const windowOpen = (session) => evaluate(session, "!!document.getElementById('scam-shield-root')");

  const loaded = await send('Extensions.loadUnpacked', { path: EXT });
  const extId = loaded.result?.id;
  check('확장 올리기', Boolean(extId), loaded.error?.message);

  return {
    evaluate, extId, light, open, pressInWindow, send, until, windowOpen, windowSoon, windowText, ws,
  };
}

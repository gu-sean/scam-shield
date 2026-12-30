/** 우클릭 검사와 글 속 링크, 긴 글, 수법별 안내 */
import { writeFileSync } from 'node:fs';
import { PAGE_PORT, RULES_ONLY, check, sleep } from './common.mjs';

export default async function (t) {
  const { evaluate, extId, light, open, options, pressInWindow, send, until, windowOpen, windowSoon, windowText } = t;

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

  // 뒤 시험이 이어서 씀
  Object.assign(t, { bg, member, memberId, pasteLink });
}

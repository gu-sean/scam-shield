/** 사이트 경고: 가짜 도메인, 가짜 로그인 화면, 화면 가리기 */
import { writeFileSync } from 'node:fs';
import { PAGE_PORT, check, sleep } from './common.mjs';

export default async function (t) {
  const { evaluate, extId, light, open, options, pressInWindow, send, until, windowOpen, windowSoon } = t;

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

  // 뒤 시험이 이어서 씀
  Object.assign(t, { site });
}

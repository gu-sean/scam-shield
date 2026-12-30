/** 설치 안내, 피해 대처, AI 키 설정 화면 */
import { writeFileSync } from 'node:fs';
import { check, sleep } from './common.mjs';

export default async function (t) {
  const { evaluate, extId, light, open, pressInWindow, send, until, windowOpen } = t;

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

  // 뒤 시험이 이어서 씀
  Object.assign(t, { options });
}

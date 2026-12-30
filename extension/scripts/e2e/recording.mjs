/** 녹음 검사 */
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { SPEECH_WAV, check, sleep } from './common.mjs';

export default async function (t) {
  const { evaluate, filePage, profile, send } = t;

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
}

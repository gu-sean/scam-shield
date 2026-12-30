/** 사진 검사: 글자, QR, 여러 장, 멈추기 */
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { PAGE_PORT, check, sleep } from './common.mjs';
import { QR_ROWS, REAL_QR, qrRects } from './samples.mjs';

export default async function (t) {
  const { evaluate, extId, filePage, light, open, profile, seenFiles, send, until } = t;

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
}

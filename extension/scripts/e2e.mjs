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
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { CHROME, PORT, failures, sleep } from './e2e/common.mjs';
import { page } from './e2e/samples.mjs';
import { connect } from './e2e/browser.mjs';
import install from './e2e/install.mjs';
import sites from './e2e/sites.mjs';
import trade from './e2e/trade.mjs';
import popup from './e2e/popup.mjs';
import contextMenu from './e2e/context-menu.mjs';
import siteStatus from './e2e/site-status.mjs';
import files from './e2e/files.mjs';
import photos from './e2e/photos.mjs';
import recording from './e2e/recording.mjs';
import history from './e2e/history.mjs';
import network from './e2e/network.mjs';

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
  const t = { ...(await connect()), profile };
  // 순서대로 돌림: 뒤 시험이 앞에서 연 화면과 남긴 기록을 이어서 봄
  for (const run of [install, sites, trade, popup, contextMenu, siteStatus, files, photos, recording, history, network]) await run(t);

  // Edge는 실행 프로세스를 끝내도 브라우저가 남으므로 프로토콜로 먼저 닫음
  await Promise.race([t.send('Browser.close'), sleep(3000)]);
  t.ws.close();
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

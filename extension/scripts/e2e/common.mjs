/** 시험이 함께 쓰는 설정과 결과 기록 */
import { resolve } from 'node:path';

export const CHROME =
  process.env.CHROME ??
  {
    win32: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    darwin: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  }[process.platform] ??
  'google-chrome';
export const API = process.env.API_BASE ?? 'http://localhost:8000';
// 팝업에 넣을 메시지. 화면 확인용으로 바꿔 넣을 수 있음 (판정이 '주의' 이상인 메시지여야 통과)
export const POPUP_TEXT = process.env.E2E_POPUP_TEXT ?? '엄마 나 폰 고장나서 이 번호로 연락해 010-1234-5678 급하게 100만원만 보내줘';
export const EXT = resolve('.output/chrome-mv3');
export const PORT = 9333;
export const PAGE_PORT = 8769;
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export const failures = [];
export function check(name, ok, detail = '') {
  console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}${detail ? ` (${detail})` : ''}`);
  if (!ok) failures.push(name);
}

// 자체 AI 모델 파일은 저장소에 없음: CI처럼 규칙만으로 띄운 서버면 E2E_RULES_ONLY=1
export const RULES_ONLY = process.env.E2E_RULES_ONLY === '1';

// 녹음 받아쓰기는 모델(77MB)이 있을 때만 봄: E2E_SPEECH=<모델 폴더>;<녹음.wav>, 빌드는 VITE_MODEL_HOST=http://127.0.0.1:<PAGE_PORT>/
export const [SPEECH_MODELS, SPEECH_WAV] = (process.env.E2E_SPEECH ?? '').split(';');

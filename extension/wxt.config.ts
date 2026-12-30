import { readdir, readFile, writeFile } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { defineConfig } from 'wxt';

// 사진 속 글자 읽기(lib/media/image.ts)에 쓰는 엔진과 학습 파일. 확장은 밖에서 코드를 받아 올 수 없어 함께 넣음 (약 8.5MB)
// 큰 파일을 저장소에 두지 않도록 빌드할 때 node_modules에서 복사함
const OCR_FILES = [
  'tesseract.js/dist/worker.min.js',
  'tesseract.js-core/tesseract-core-simd-lstm.wasm.js',
  '@tesseract.js-data/kor/4.0.0_best_int/kor.traineddata.gz',
  '@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz',
];

// 녹음 받아쓰기(lib/media/speech-worker.ts)의 실행 엔진 (약 14MB). 음성 모델은 사용자가 누를 때 따로 내려받음
const SPEECH_FILES = [
  'onnxruntime-web/dist/ort-wasm-simd-threaded.mjs',
  'onnxruntime-web/dist/ort-wasm-simd-threaded.wasm',
];

// 라이브러리에 기본값으로 든 외부 코드 주소. 엔진은 확장 안의 파일을 쓰므로 쓰이지 않지만,
// 웹스토어 심사에서 외부 코드를 불러오는 것으로 볼 수 있어 확장 안 경로로 바꿈
const CDN = /https:\/\/(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com|esm\.sh)\//g;

async function removeCdn(dir: string) {
  for (const f of await readdir(dir, { recursive: true })) {
    if (!/\.m?js$/.test(f)) continue;
    const path = join(dir, f);
    const code = await readFile(path, 'utf8');
    const local = code.replace(CDN, '/');
    if (local !== code) await writeFile(path, local);
  }
}

export default defineConfig({
  modules: ['@wxt-dev/module-react'],
  hooks: {
    'build:publicAssets': (_wxt, files) => {
      for (const [dir, list] of [['ocr', OCR_FILES], ['speech', SPEECH_FILES]] as const) {
        for (const f of list) {
          files.push({ absoluteSrc: resolve('node_modules', f), relativeDest: `${dir}/${f.split('/').pop()}` });
        }
      }
    },
    'build:done': async (wxt) => {
      if (wxt.config.command === 'build') await removeCdn(wxt.config.outDir);
    },
  },
  vite: () => ({
    worker: { format: 'es' },
    // 그래픽 카드용 엔진(27MB) 대신 CPU용(14MB)만 씀
    // (엔진 파일은 위에서 speech/로 복사하므로 묶음에 또 넣지 않는 판을 고름)
    resolve: { alias: { 'onnxruntime-web/webgpu': resolve('node_modules/onnxruntime-web/dist/ort.wasm.min.mjs') } },
  }),
  // 함수로 둬야 .env 파일(.env.production 등)을 읽은 뒤에 만들어짐. lib/api.ts의 API_BASE와 같은 값을 씀
  manifest: () => {
    const apiBase = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000';
    return {
      name: 'Scam Shield - 사기 탐지',
      description: '피싱 사이트, 메신저 사칭, 중고거래 사기를 알려진 수법과 비교해 알려줍니다.',
      // contextMenus: 우클릭 "사기인지 검사", storage: 설정·설치 ID·목록 캐시, alarms: 목록 주기적 갱신
      permissions: ['storage', 'contextMenus', 'activeTab', 'alarms'],
      // 글자 인식 엔진(WebAssembly)을 확장 화면에서 돌리기 위한 허용. 바깥 스크립트는 여전히 막힘
      content_security_policy: { extension_pages: "script-src 'self' 'wasm-unsafe-eval'; object-src 'self'" },
      // 확장 화면을 격리해야 받아쓰기가 CPU 여러 개를 쓸 수 있음
      cross_origin_embedder_policy: { value: 'require-corp' },
      cross_origin_opener_policy: { value: 'same-origin' },
      // 백그라운드가 분석 API를 CORS 없이 호출하기 위한 권한
      host_permissions: [`${new URL(apiBase).origin}/*`],
      // 설정 화면에서 '내 AI 키'를 연결할 때만 그 회사 주소 하나를 허락받음 (lib/text/llm.ts PROVIDERS)
      optional_host_permissions: ['https://generativelanguage.googleapis.com/*', 'https://api.groq.com/*'],
    };
  },
});

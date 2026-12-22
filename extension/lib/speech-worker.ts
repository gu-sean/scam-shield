/// <reference lib="webworker" />
/** 받아쓰기 일꾼. 화면이 멈추지 않게 따로 돌린다 (lib/speech.ts가 띄움) */
import { env, pipeline, type ProgressInfo } from '@huggingface/transformers';
import { tidySpeech } from './speech-text';

export interface SpeechJob {
  pieces: Float32Array[];
  model: string;
  revision: string;
  host: string;
  /** 확장에 함께 넣은 실행 엔진의 주소 (끝에 /) */
  engine: string;
  threads: number;
}
export type SpeechEvent =
  | { type: 'download'; percent: number }
  | { type: 'progress'; percent: number }
  | { type: 'done'; text: string }
  | { type: 'error'; stage: 'load' | 'run'; message: string };

const post = (e: SpeechEvent) => self.postMessage(e);

self.onmessage = async ({ data }: MessageEvent<SpeechJob>) => {
  let stage: 'load' | 'run' = 'load';
  try {
    env.allowLocalModels = false;
    env.remoteHost = data.host;
    // revision 옵션만으로는 일부 파일을 최신판(main)에서 받는다. 주소 틀에 판을 박아 둔다
    env.remotePathTemplate = `{model}/resolve/${data.revision}/`;
    env.useWasmCache = false; // 켜면 엔진을 blob으로 실행하려다 확장 보안 정책에 막힌다
    const wasm = env.backends.onnx.wasm!;
    wasm.wasmPaths = { mjs: `${data.engine}ort-wasm-simd-threaded.mjs`, wasm: `${data.engine}ort-wasm-simd-threaded.wasm` };
    wasm.numThreads = data.threads;

    const files = new Map<string, [number, number]>();
    const asr = await pipeline('automatic-speech-recognition', data.model, {
      revision: data.revision,
      dtype: 'q8',
      device: 'wasm',
      progress_callback: (p: ProgressInfo) => {
        if (p.status !== 'progress' || !p.file.endsWith('.onnx')) return;
        files.set(p.file, [p.loaded, p.total]);
        if (files.size < 2) return; // 두 파일의 크기를 다 알아야 퍼센트가 뒤로 가지 않는다
        const [got, all] = [...files.values()].reduce(([a, b], [c, d]) => [a + c, b + d], [0, 0]);
        post({ type: 'download', percent: Math.round((got / all) * 100) });
      },
    });
    stage = 'run';
    const lines: string[] = [];
    for (const [i, piece] of data.pieces.entries()) {
      post({ type: 'progress', percent: Math.round((i / data.pieces.length) * 100) });
      const out = await asr(piece, { language: 'korean', task: 'transcribe' });
      lines.push((Array.isArray(out) ? out[0]! : out).text);
    }
    post({ type: 'done', text: tidySpeech(lines.join('\n')) });
  } catch (e) {
    post({ type: 'error', stage, message: String(e) });
  }
};

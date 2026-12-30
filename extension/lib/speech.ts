/**
 * 녹음 받아쓰기 (실험). 녹음은 이 브라우저 안에서만 다루고 어디로도 보내지 않음
 * 실행 엔진은 확장에 들어 있고, 음성 모델(약 77MB, 데이터 파일)은 사용자가 누를 때 한 번만 내려받아 브라우저에 둠
 */
import { browser } from 'wxt/browser';
import { lengthText, MAX_SECONDS, SAMPLE_RATE, splitAudio } from './speech-text';
import type { SpeechEvent, SpeechJob } from './speech-worker';

export const MODEL_SIZE = '약 77MB';
const MODEL = 'onnx-community/whisper-base';
// 내려받는 파일이 나중에 바뀌지 않게 판을 고정함
const REVISION = '27a07b4b52b3a4c5886134bb4320e93e1a4bbc7c';
const HOST = import.meta.env.VITE_MODEL_HOST ?? 'https://huggingface.co/';
const CACHE = 'transformers-cache';

export class SpeechError extends Error {}
/** 사용자가 취소함. 오류가 아님 */
export class SpeechCanceled extends Error {}

/** 모델을 이미 내려받았는지 */
export async function modelReady(): Promise<boolean> {
  if (!(await caches.has(CACHE))) return false;
  const saved = (await (await caches.open(CACHE)).keys()).map((r) => r.url);
  return ['encoder_model_quantized.onnx', 'decoder_model_merged_quantized.onnx'].every((f) =>
    saved.some((u) => u.includes(REVISION) && u.endsWith(f)),
  );
}

export const removeModel = () => caches.delete(CACHE);

async function decode(file: Blob): Promise<Float32Array> {
  // 16kHz로 바꿔 읽음
  const audio = await new OfflineAudioContext(1, 1, SAMPLE_RATE).decodeAudioData(await file.arrayBuffer());
  const mono = new Float32Array(audio.length);
  for (let c = 0; c < audio.numberOfChannels; c++) {
    const channel = audio.getChannelData(c);
    for (let i = 0; i < mono.length; i++) mono[i]! += channel[i]! / audio.numberOfChannels;
  }
  return mono;
}

export interface Transcript {
  text: string;
  /** 길어서 앞부분만 받아썼는지 */
  cut: boolean;
}

/** 받아쓰지 못했을 때의 다른 길 */
const WRITE_DOWN = '방패 아이콘을 눌러 들은 내용을 직접 적고 검사하세요.';
export const LISTEN_FAILED = `녹음을 받아쓰지 못했습니다. ${WRITE_DOWN}`;

export async function transcribe(
  file: Blob,
  onStatus: (status: string) => void,
  signal: AbortSignal,
): Promise<Transcript> {
  let audio: Float32Array;
  try {
    audio = await decode(file);
  } catch {
    throw new SpeechError('이 녹음 형식은 읽지 못합니다. m4a, mp3, wav로 저장해 다시 넣어 보세요.');
  }
  if (signal.aborted) throw new SpeechCanceled(); // 읽는 동안에는 멈출 수 없어 읽고 나서 봄
  const pieces = splitAudio(audio);
  const length = lengthText(Math.min(MAX_SECONDS, audio.length / SAMPLE_RATE));
  if (pieces.length === 0) throw new SpeechError(`녹음에서 말소리를 찾지 못했습니다. ${WRITE_DOWN}`);

  const worker = new Worker(new URL('./speech-worker.ts', import.meta.url), { type: 'module' });
  try {
    const text = await new Promise<string>((resolve, reject) => {
      signal.addEventListener('abort', () => reject(new SpeechCanceled()));
      worker.onerror = () => reject(new SpeechError(`받아쓰기를 시작하지 못했습니다. ${WRITE_DOWN}`));
      worker.onmessage = ({ data }: MessageEvent<SpeechEvent>) => {
        if (data.type === 'download') onStatus(`받아쓰기 파일을 준비하는 중… ${data.percent}%`);
        if (data.type === 'progress') onStatus(`${length} 길이의 녹음을 받아쓰는 중…${data.percent ? ` ${data.percent}%` : ''}`);
        if (data.type === 'done') resolve(data.text);
        if (data.type === 'error') {
          console.warn('받아쓰기 실패', data.message);
          reject(
            new SpeechError(
              data.stage === 'load'
                ? '받아쓰기 파일을 준비하지 못했습니다. 인터넷 연결과 남은 저장 공간을 확인하세요.'
                : LISTEN_FAILED,
            ),
          );
        }
      };
      worker.postMessage({
        pieces,
        model: MODEL,
        revision: REVISION,
        host: HOST,
        engine: browser.runtime.getURL('/speech/' as never),
        // 여러 갈래 계산은 화면이 격리되어 있을 때만 됨 (wxt.config.ts의 cross_origin_*)
        threads: crossOriginIsolated ? Math.min(4, Math.max(1, navigator.hardwareConcurrency >> 1)) : 1,
      } satisfies SpeechJob);
    });
    return { text, cut: audio.length > MAX_SECONDS * SAMPLE_RATE };
  } finally {
    worker.terminate();
  }
}

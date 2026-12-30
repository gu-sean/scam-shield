/**
 * 사진 속 글자(OCR)와 QR을 이 브라우저 안에서 읽음. 사진은 어디로도 보내지 않음
 * 인식 엔진(tesseract.js)과 한국어·영어 학습 파일은 확장에 함께 들어 있어 따로 내려받지 않음 (wxt.config.ts)
 */
import { browser } from 'wxt/browser';
import type { Gray, Stacked } from './ocr-flat';
import { densest, inkiness, MAX_PIXELS, NO_INK, ocrScale, tidyOcr } from './ocr-text';
import { type QrMark, qrMarks, readQrs } from './qr';

export interface ImageText {
  text: string;
  qrs: QrMark[];
}

const asset = (path: string) => browser.runtime.getURL(`/ocr/${path}` as never);

function grayOf(canvas: HTMLCanvasElement): Gray {
  const { width, height } = canvas;
  const rgba = canvas.getContext('2d', { willReadFrequently: true })!.getImageData(0, 0, width, height).data;
  const data = new Uint8ClampedArray(width * height);
  for (let i = 0; i < data.length; i++) data[i] = rgba[i * 4]! * 0.299 + rgba[i * 4 + 1]! * 0.587 + rgba[i * 4 + 2]! * 0.114;
  return { data, width, height };
}

/** 줄 찾기에 쓸 시간. 넘으면 원래 그림을 읽힘 */
const STACK_MS = 20_000;

/** null: 글로 보이는 줄이 없음, 'noise': 잔무늬이거나 빽빽한 문서, 'late': 시간이 모자라 알 수 없음 */
type Found = Stacked | 'noise' | 'late' | null;

function stackLines(image: Gray, hint?: number): Promise<Found> {
  return new Promise((resolve) => {
    const worker = new Worker(new URL('./ocr-flat-worker.ts', import.meta.url), { type: 'module' });
    const finish = (result: Found) => {
      worker.terminate();
      resolve(result);
    };
    worker.onmessage = ({ data }: MessageEvent<Found>) => finish(data);
    worker.onerror = () => finish('late'); // 원래 그림을 읽힘
    setTimeout(() => finish('late'), STACK_MS);
    worker.postMessage({ image, hint });
  });
}

/** 이보다 작은 글씨는 두 배로 키워 다시 찾음 (PC 화면 캡처) */
const SMALL = 24;

/** 말을 한 줄씩 쌓은 그림. 글로 보이는 줄이 없으면 null, 잔무늬면 'noise' */
async function stacked(canvas: HTMLCanvasElement): Promise<HTMLCanvasElement | 'noise' | 'late' | null> {
  let found = await stackLines(grayOf(canvas));
  if (typeof found === 'string') return found;
  if (found && found.size < SMALL && canvas.width * canvas.height * 4 <= MAX_PIXELS) {
    const twice = document.createElement('canvas');
    twice.width = canvas.width * 2;
    twice.height = canvas.height * 2;
    const ctx = twice.getContext('2d', { willReadFrequently: true })!;
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(canvas, 0, 0, twice.width, twice.height);
    const larger = await stackLines(grayOf(twice), found.size * 2);
    if (larger && typeof larger !== 'string') found = larger;
  }
  if (!found) return null;
  const out = document.createElement('canvas');
  out.width = found.width;
  out.height = found.height;
  const image = new ImageData(found.width, found.height);
  for (let i = 0; i < found.data.length; i++) {
    image.data[i * 4] = image.data[i * 4 + 1] = image.data[i * 4 + 2] = found.data[i]!;
    image.data[i * 4 + 3] = 255;
  }
  out.getContext('2d')!.putImageData(image, 0, 0);
  return out;
}

/** 줄을 쌓아 읽은 결과가 이보다 못 미더우면 원래 그림도 읽어 나은 쪽을 씀 */
const SURE = 70;

/** 방향을 알아볼 때 읽는 조각의 크기. 글이 가장 많아 보이는 곳에서 자름. 네 방향을 한 번에 1초쯤씩 읽음 */
const PROBE = 900;
/** 돌린 쪽이 이만큼은 더 미더워야 돌림 (누운 글도 60 안팎이 나옴) */
const CLEARLY = 10;

/** 어느 방향으로도 이만큼 미덥게 읽히지 않으면 풍경 같은 글 없는 사진임 (글 사진은 바른 방향에서 79 이상) */
const SOME = 50;

/** 잔무늬인지 빽빽한 문서인지 가를 때 읽는 조각. 문서를 읽는 시간이 거의 늘지 않게 작게 함 */
const GLIMPSE = 400; // 무늬는 미더움 29, 흐리거나 기운 문서도 64 이상

function busiest(canvas: HTMLCanvasElement, side = PROBE): HTMLCanvasElement {
  const { data, width, height } = grayOf(canvas);
  const out = document.createElement('canvas');
  out.width = Math.min(side, width);
  out.height = Math.min(side, height);
  const [x, y] = densest(data, width, height, out.width, out.height);
  out.getContext('2d')!.drawImage(canvas, -x, -y);
  return out;
}

async function straight(canvas: HTMLCanvasElement): Promise<HTMLCanvasElement> {
  const lines = await stacked(canvas);
  return lines && typeof lines !== 'string' ? lines : canvas;
}

function turned(canvas: HTMLCanvasElement, quarter: number): HTMLCanvasElement {
  const out = document.createElement('canvas');
  const side = quarter % 2 === 1;
  out.width = side ? canvas.height : canvas.width;
  out.height = side ? canvas.width : canvas.height;
  const ctx = out.getContext('2d', { willReadFrequently: true })!;
  ctx.translate(out.width / 2, out.height / 2);
  ctx.rotate((quarter * Math.PI) / 2);
  ctx.drawImage(canvas, -canvas.width / 2, -canvas.height / 2);
  return out;
}

/** 글자처럼 생긴 잔무늬 사진은 몇 분도 걸림. 처음 읽기와, 방향을 바꿔 더 읽어 보기에 쓸 시간 */
const FIRST_MS = 60_000;
/** 글로 보이는 줄을 찾지 못한 사진의 처음 읽기. 대개 풍경이나 무늬 */
const UNLIKELY_MS = 30_000;
const EXTRA_MS = 15_000;

/** 시간 안에 끝나지 않으면 null (일꾼은 readImage가 끝낼 때 멈춤) */
const within = <T>(work: Promise<T>, ms: number): Promise<T | null> =>
  Promise.race([work, new Promise<null>((resolve) => setTimeout(() => resolve(null), Math.max(0, ms)))]);

/** again: 결과가 못 미더워 원래 그림을 한 번 더 읽는 중 */
export async function readImage(
  image: Blob,
  onProgress: (percent: number, again: boolean) => void,
  signal: AbortSignal,
): Promise<ImageText> {
  const bitmap = await createImageBitmap(image);
  const scale = ocrScale(bitmap.width, bitmap.height);
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(1, Math.round(bitmap.width * scale));
  canvas.height = Math.max(1, Math.round(bitmap.height * scale));
  const ctx = canvas.getContext('2d', { willReadFrequently: true })!;
  ctx.imageSmoothingQuality = 'high';
  ctx.fillStyle = '#fff'; // 투명한 배경의 PNG
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.filter = 'grayscale(1)';
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();

  const { default: jsQR } = await import('jsqr');
  const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height);
  const codes = await readQrs(jsQR, pixels.data, pixels.width, pixels.height, signal);
  const qrs = qrMarks(codes, pixels.width, pixels.height);
  // QR 무늬를 글자로 잘못 읽지 않게 지움
  ctx.filter = 'none';
  for (const { corners } of codes) {
    ctx.beginPath();
    for (const p of corners) ctx.lineTo(p.x, p.y);
    ctx.fill();
  }

  // 글자 테두리가 하나도 없는 사진은 인식 엔진을 부르지 않음
  const gray = grayOf(canvas);
  if (inkiness(gray.data, gray.width, gray.height) < NO_INK) return { text: '', qrs };

  const stacking = stacked(canvas); // 인식 엔진을 불러오는 동안 함께 함
  let again = false;
  const { createWorker, PSM } = await import('tesseract.js');
  const worker = await createWorker(['kor', 'eng'], 1, {
    workerPath: asset('worker.min.js'),
    corePath: asset('tesseract-core-simd-lstm.wasm.js'),
    langPath: asset('').replace(/\/$/, ''),
    workerBlobURL: false, // 확장 화면은 blob 스크립트를 막음
    cacheMethod: 'none',
    logger: (m) => {
      if (m.status === 'recognizing text') onProgress(Math.round(m.progress * 100), again);
    },
  });
  const stopped = new Promise<never>((_, reject) => signal.addEventListener('abort', () => reject(signal.reason)));
  stopped.catch(() => undefined);
  try {
    signal.throwIfAborted(); // 엔진을 불러오는 사이에 멈췄을 때
    await worker.setParameters({ tessedit_pageseg_mode: PSM.SINGLE_BLOCK, preserve_interword_spaces: '1' });
    const picked = await stacking;
    const noise = picked === 'noise';
    const lines = typeof picked === 'string' ? null : picked;
    const read = async (what: HTMLCanvasElement, ms: number) => (await within(Promise.race([worker.recognize(what), stopped]), ms))?.data ?? null;
    // 잔무늬 같으면 가장 빽빽한 작은 조각을 먼저 읽어 봄. 글이 아니면 전체를 읽어도 버릴 글자뿐임
    if (noise && ((await read(busiest(canvas, GLIMPSE), UNLIKELY_MS))?.confidence ?? 0) < SOME) return { text: '', qrs };
    let data = await read(lines ?? canvas, picked ? FIRST_MS : UNLIKELY_MS);
    // 잔무늬를 억지로 읽은 글자는 버림
    if (!data || (noise && data.confidence < SOME)) return { text: '', qrs };
    const until = performance.now() + EXTRA_MS;
    const left = () => until - performance.now();
    let upright = true;
    let readable = true;
    // 잔무늬는 어느 쪽으로 돌려도 글이 나오지 않음
    if (data.confidence < SURE && !noise) {
      // 옆으로 눕거나 뒤집힌 사진인지: 한 조각을 네 방향으로 읽어 견줌
      again = true;
      const piece = busiest(canvas);
      const sure: number[] = [];
      for (const quarter of [0, 1, 2, 3]) {
        const tried = await read(turned(piece, quarter), left());
        if (!tried) return { text: tidyOcr(data.text), qrs };
        sure.push(tried.confidence);
        if (sure[0]! >= 100 - CLEARLY) break; // 바로 선 글이 또렷하면 돌린 쪽이 이길 수 없음
      }
      const best = sure.indexOf(Math.max(...sure));
      readable = sure[best]! >= SOME;
      if (best && sure[best]! >= SURE && sure[best]! >= sure[0]! + CLEARLY) {
        upright = false;
        const right = turned(canvas, best);
        data = (await read(await straight(right), FIRST_MS)) ?? data;
      }
    }
    if (upright && readable && lines && data.confidence < SURE) {
      const plain = await read(canvas, left());
      if (plain && plain.confidence > data.confidence) data = plain;
    }
    return { text: tidyOcr(data.text), qrs };
  } finally {
    await worker.terminate();
  }
}

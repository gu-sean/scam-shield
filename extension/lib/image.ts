/**
 * 사진 속 글자(OCR)와 QR을 이 브라우저 안에서 읽는다. 사진은 어디로도 보내지 않는다.
 * 인식 엔진(tesseract.js)과 한국어·영어 학습 파일은 확장에 함께 들어 있어 따로 내려받지 않는다 (wxt.config.ts).
 */
import { browser } from 'wxt/browser';
import { ocrScale, tidyOcr } from './ocr-text';

export interface ImageText {
  text: string;
  /** QR 코드에 든 내용 그대로. 없으면 null */
  qr: string | null;
}

const asset = (path: string) => browser.runtime.getURL(`/ocr/${path}` as never);

export async function readImage(image: Blob, onProgress: (percent: number) => void): Promise<ImageText> {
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
  const found = jsQR(pixels.data, pixels.width, pixels.height);
  if (found) {
    // QR 무늬를 글자로 잘못 읽지 않게 지운다
    const { topLeftCorner: a, topRightCorner: b, bottomRightCorner: c, bottomLeftCorner: d } = found.location;
    ctx.filter = 'none';
    ctx.beginPath();
    for (const p of [a, b, c, d]) ctx.lineTo(p.x, p.y);
    ctx.fill();
  }

  const { createWorker, PSM } = await import('tesseract.js');
  const worker = await createWorker(['kor', 'eng'], 1, {
    workerPath: asset('worker.min.js'),
    corePath: asset('tesseract-core-simd-lstm.wasm.js'),
    langPath: asset('').replace(/\/$/, ''),
    workerBlobURL: false, // 확장 화면은 blob 스크립트를 막는다
    cacheMethod: 'none',
    logger: (m) => {
      if (m.status === 'recognizing text') onProgress(Math.round(m.progress * 100));
    },
  });
  try {
    await worker.setParameters({ tessedit_pageseg_mode: PSM.SINGLE_BLOCK, preserve_interword_spaces: '1' });
    const { data } = await worker.recognize(canvas);
    return { text: tidyOcr(data.text), qr: found?.data || null };
  } finally {
    await worker.terminate();
  }
}

/// <reference lib="webworker" />
/** 줄 쌓기 일꾼. 큰 사진은 몇 초가 걸려, 화면이 멈추지 않게 따로 돌림 (lib/image.ts가 띄움) */
import { type Gray, stackLines } from './ocr-flat';

self.onmessage = ({ data }: MessageEvent<{ image: Gray; hint?: number }>) => self.postMessage(stackLines(data.image, data.hint));

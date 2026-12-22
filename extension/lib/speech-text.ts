/** 녹음 받아쓰기의 앞뒤 처리. 브라우저 없이 시험할 수 있게 나눈다 */

export const SAMPLE_RATE = 16_000;
/** 받아쓰는 데 녹음 길이만큼 걸리기도 해서 앞부분만 한다 */
export const MAX_SECONDS = 5 * 60;
const MAX_PIECE = 28; // 모델은 한 번에 30초까지 듣는다
const SEARCH = 6; // 말 가운데서 자르지 않게, 끝 6초 안에서 가장 조용한 곳을 찾는다
const FRAME = SAMPLE_RATE / 10;
const QUIET = 0.003;

const loudness = (x: Float32Array, from: number, to: number) => {
  let sum = 0;
  for (let i = from; i < to; i++) sum += x[i]! * x[i]!;
  return Math.sqrt(sum / Math.max(1, to - from));
};

/** 28초 이하 조각으로 나눈다. 소리가 없는 조각은 뺀다 (모델이 없는 말을 지어낸다) */
export function splitAudio(audio: Float32Array): Float32Array[] {
  const pieces: Float32Array[] = [];
  const end = Math.min(audio.length, MAX_SECONDS * SAMPLE_RATE);
  for (let start = 0; start < end; ) {
    let cut = Math.min(end, start + MAX_PIECE * SAMPLE_RATE);
    if (cut < end) {
      let best = Infinity;
      const limit = cut;
      for (let f = limit - SEARCH * SAMPLE_RATE; f + FRAME <= limit; f += FRAME) {
        const level = loudness(audio, f, f + FRAME);
        if (level < best) {
          best = level;
          cut = f + FRAME / 2;
        }
      }
    }
    const piece = audio.subarray(start, cut);
    let peak = 0;
    for (let f = 0; f < piece.length; f += FRAME) peak = Math.max(peak, loudness(piece, f, Math.min(piece.length, f + FRAME)));
    if (peak > QUIET) pieces.push(piece);
    start = cut;
  }
  return pieces;
}

const SPOKEN: Record<string, string> = {
  공: '0', 영: '0', 일: '1', 이: '2', 삼: '3', 사: '4', 오: '5', 육: '6', 륙: '6', 칠: '7', 팔: '8', 구: '9',
};
// 불러 준 번호: "공일공 일이삼사 오육칠팔", "0 1 0, 1 2 3 4". 숫자로 붙여야 가리기(lib/mask.ts)가 알아본다
const SPOKEN_NUMBER = /(?<![가-힣\d])[공영일이삼사오육륙칠팔구\d](?:[\s,.\-에]*[공영일이삼사오육륙칠팔구\d]){8,}/g;

export function tidySpeech(raw: string): string {
  return raw
    .replace(/\uFFFD/g, '')
    .replace(/(.{2,30}?)\1{3,}/g, (m, once: string) => (/[가-힣]/.test(once) ? once : m)) // 같은 말을 끝없이 되풀이하는 모델의 버릇
    .replace(SPOKEN_NUMBER, (m) => m.replace(/[^\d공영일이삼사오육륙칠팔구]/g, '').replace(/[가-힣]/g, (c) => SPOKEN[c]!))
    .replace(/[ \t]+/g, ' ')
    .trim();
}

export const isAudioName = (name: string) => /\.(m4a|mp3|wav|ogg|oga|opus|webm|aac|flac|amr|3gp|3ga)$/i.test(name.trim());

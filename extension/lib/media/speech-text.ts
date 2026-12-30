/** 녹음 받아쓰기의 앞뒤 처리. 브라우저 없이 시험할 수 있게 나눔 */

export const SAMPLE_RATE = 16_000;
/** 받아쓰는 데 녹음 길이만큼 걸리기도 해서 앞부분만 함 */
export const MAX_SECONDS = 5 * 60;
const MAX_PIECE = 28; // 모델은 한 번에 30초까지 들음
const SEARCH = 6; // 말 가운데서 자르지 않게, 끝 6초 안에서 가장 조용한 곳을 찾음
const FRAME = SAMPLE_RATE / 10;
// 소리가 없다고 볼 크기: 가장 큰 말소리의 3%. 작게 녹음된 파일도 받아쓰게 녹음마다 다르게 잡음
const QUIET_SHARE = 0.03;
const SILENCE = 0.0003; // 가장 큰 소리도 이보다 작으면 빈 녹음

const loudness = (x: Float32Array, from: number, to: number) => {
  let sum = 0;
  for (let i = from; i < to; i++) sum += x[i]! * x[i]!;
  return Math.sqrt(sum / Math.max(1, to - from));
};

/** 28초 이하 조각으로 나눔. 소리가 없는 조각은 뺌 (모델이 없는 말을 지어냄) */
export function splitAudio(audio: Float32Array): Float32Array[] {
  const pieces: Float32Array[] = [];
  const end = Math.min(audio.length, MAX_SECONDS * SAMPLE_RATE);
  let loudest = 0;
  for (let f = 0; f < end; f += FRAME) loudest = Math.max(loudest, loudness(audio, f, Math.min(end, f + FRAME)));
  const quiet = Math.max(SILENCE, Math.min(0.003, loudest * QUIET_SHARE));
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
    if (peak > quiet) pieces.push(piece);
    start = cut;
  }
  return pieces;
}

/** 보통 1초에 네다섯 글자를 말함. 소리가 난 시간에 견줘 이보다 적으면 모델이 도중에 그만둔 것으로 봄 */
const FEWEST_PER_SECOND = 3.6;

/** 받아쓴 글이 너무 짧으면 가운데 조용한 곳에서 나눈 두 조각. 멀쩡하면 null */
export function retryHalves(piece: Float32Array, text: string): [Float32Array, Float32Array] | null {
  let loudest = 0;
  const levels: number[] = [];
  for (let f = 0; f + FRAME <= piece.length; f += FRAME) levels.push(loudness(piece, f, f + FRAME));
  for (const level of levels) loudest = Math.max(loudest, level);
  const spoken = levels.filter((level) => level > loudest * 0.1).length / 10;
  if (spoken < 4 || text.replace(/[\s.,?!]/g, '').length >= spoken * FEWEST_PER_SECOND) return null;
  let best = levels.length >> 1;
  for (let i = Math.floor(levels.length * 0.3); i < levels.length * 0.7; i++) if (levels[i]! < levels[best]!) best = i;
  const cut = best * FRAME + FRAME / 2;
  return [piece.subarray(0, cut), piece.subarray(cut)];
}

const SPOKEN: Record<string, string> = {
  공: '0', 영: '0', 일: '1', 이: '2', 삼: '3', 사: '4', 오: '5', 육: '6', 륙: '6', 칠: '7', 팔: '8', 구: '9',
};
// 불러 준 번호: "공일공 일이삼사 오육칠팔", "0 1 0, 1 2 3 4". 숫자로 붙여야 가리기(lib/text/mask.ts)가 알아봄
const SPOKEN_NUMBER = /(?<![가-힣\d])[공영일이삼사오육륙칠팔구\d](?:[\s,.\-에]*[공영일이삼사오육륙칠팔구\d]){8,}/g;

// 받아쓰기가 자주 틀리는 사기 통화의 핵심 낱말. 앞뒤 말이 맞을 때만 고침
const HEARD: [RegExp, string][] = [
  [/(?:이쁜|이쁨|입끔|입뿐|잎금)(?=\s?(?:먼저|부터|해\s?(?:주|드|야)|하시|하셔|하세|확인|부탁))/g, '입금'],
  [/계약\s?끔/g, '계약금'],
  [/선\s?입끔/g, '선입금'],
  [/(?:적음이|저금니|저금이|적금리)\s?(?=(?:대환|대화한|대한|대완)?\s?대출)/g, '저금리 '],
  [/(?:대화한|대완)\s?(?=대출)/g, '대환'],
  [/(?:명예|명이|명의)\s?(?:도용|부용|두용)/g, '명의 도용'],
  [/(?:개좌|계자|게좌|괴좌)(?=\s?(?:로|번호|에|를|이체|입금))/g, '계좌'],
  [/(?:랩|엡|웹)(?=을?\s?설치)/g, '앱'],
  [/(?:수수뇨|수술료)(?=\s?(?:를|가|는|먼저|입금|\d))/g, '수수료'],
];

export function tidySpeech(raw: string): string {
  return raw
    .replace(/\uFFFD/g, '')
    .replace(/(.{2,30}?)\1{3,}/g, (m, once: string) => (/[가-힣]/.test(once) ? once : m)) // 같은 말을 끝없이 되풀이하는 모델의 버릇
    .replace(SPOKEN_NUMBER, (m) => m.replace(/[^\d공영일이삼사오육륙칠팔구]/g, '').replace(/[가-힣]/g, (c) => SPOKEN[c]!))
    .replace(/[ \t]+/g, ' ')
    .replace(/[\s\S]+/, (m) => HEARD.reduce((t, [from, to]) => t.replace(from, to), m))
    .trim();
}

export const isAudioName = (name: string) => /\.(m4a|mp3|wav|ogg|oga|opus|webm|aac|flac|amr|3gp|3ga)$/i.test(name.trim());

/** 87 → '1분 27초' */
export function lengthText(seconds: number): string {
  const s = Math.max(1, Math.round(seconds));
  const m = Math.floor(s / 60);
  return [m && `${m}분`, s % 60 && `${s % 60}초`].filter(Boolean).join(' ');
}

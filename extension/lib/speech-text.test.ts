import { describe, expect, it } from 'vitest';
import { maskText } from './mask';
import { isAudioName, MAX_SECONDS, SAMPLE_RATE, splitAudio, tidySpeech } from './speech-text';

const tone = (seconds: number) => Float32Array.from({ length: seconds * SAMPLE_RATE }, (_, i) => Math.sin(i / 10) * 0.2);

describe('녹음 나누기', () => {
  it('짧은 녹음은 그대로', () => expect(splitAudio(tone(10)).map((p) => p.length)).toEqual([10 * SAMPLE_RATE]));
  it('긴 녹음은 조용한 곳에서 자르고 빠뜨리지 않는다', () => {
    const x = tone(50);
    x.fill(0, 25 * SAMPLE_RATE, 26 * SAMPLE_RATE);
    const [a, b] = splitAudio(x);
    expect(a!.length / SAMPLE_RATE).toBeGreaterThan(24.9);
    expect(a!.length / SAMPLE_RATE).toBeLessThan(26.1);
    expect(a!.length + b!.length).toBe(x.length);
  });
  it('소리가 없으면 받아쓰지 않는다', () => expect(splitAudio(new Float32Array(10 * SAMPLE_RATE))).toEqual([]));
  it('너무 길면 앞부분만', () => {
    const total = splitAudio(tone(MAX_SECONDS + 40)).reduce((n, p) => n + p.length, 0);
    expect(total).toBe(MAX_SECONDS * SAMPLE_RATE);
  });
});

describe('받아쓴 글 다듬기', () => {
  it.each(['공일공 일이삼사 오육칠팔', '0 1 0 1 2 3 4 5 6 7 8', '010, 1234, 5678', '공일공에 일이삼사에 오육칠팔'])(
    '불러 준 번호를 가린다: %s',
    (n) => expect(maskText(tidySpeech(`제 번호는 ${n} 입니다`))).toBe('제 번호는 010-****-5678 입니다'),
  );
  it.each(['이 사람이 오늘 일이 있어서 못 온대요', '삼십만 원만 보내 줘', '구 사장님 이 일 어떻게 됐어요'])('보통 말은 그대로: %s', (t) =>
    expect(tidySpeech(t)).toBe(t));
  it('되풀이한 말을 줄인다', () => expect(tidySpeech('네 알겠습니다. 감사합니다. 감사합니다. 감사합니다. 감사합니다. 감사합니다.')).toBe('네 알겠습니다. 감사합니다.'));
  it('큰 금액의 0은 줄이지 않는다', () => expect(tidySpeech('1000000000원')).toBe('1000000000원'));
});

it('녹음 파일 이름', () => {
  expect(['통화.m4a', 'a.MP3', '음성.amr'].every(isAudioName)).toBe(true);
  expect(['a.mp3.apk', '문서.pdf', 'm4a'].some(isAudioName)).toBe(false);
});

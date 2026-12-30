import { describe, expect, it } from 'vitest';
import { maskText } from '../text/mask';
import { isAudioName, lengthText, MAX_SECONDS, retryHalves, SAMPLE_RATE, splitAudio, tidySpeech } from './speech-text';

const tone = (seconds: number) => Float32Array.from({ length: seconds * SAMPLE_RATE }, (_, i) => Math.sin(i / 10) * 0.2);

it('녹음 길이를 읽기 쉽게 적는다', () => expect([0.2, 24, 60, 87].map(lengthText)).toEqual(['1초', '24초', '1분', '1분 27초']));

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
  it('작게 녹음된 파일도 받아쓰고, 그 안의 빈 곳은 뺀다', () => {
    const x = tone(60).map((v, i) => (i < 30 * SAMPLE_RATE ? v * 0.01 : v * 0.0001));
    const pieces = splitAudio(x);
    expect(pieces.length).toBeGreaterThan(0);
    expect(pieces.reduce((n, p) => n + p.length, 0)).toBeLessThan(60 * SAMPLE_RATE);
  });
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
  it.each([
    ['그러니까 이쁜 먼저 해주세요', '그러니까 입금 먼저 해주세요'],
    ['명예 부용 사건에 연루되셨습니다', '명의 도용 사건에 연루되셨습니다'],
    ['고객님 적음이 대화한 대출 승인되셨습니다', '고객님 저금리 대환대출 승인되셨습니다'],
    ['유출 확인 랩을 설치해 주세요', '유출 확인 앱을 설치해 주세요'],
  ])('자주 틀리는 사기 낱말을 바로잡는다: %s', (heard, meant) => expect(tidySpeech(heard)).toBe(meant));
  it.each(['이쁜 옷 샀어', '명예 회원이 됐어', '명의는 엄마 이름이야', '걔랑 대화한 내용 보내 줘', '웹 사이트 만들었어', '계자 들어간 이름'])('비슷한 보통 말은 그대로: %s', (t) =>
    expect(tidySpeech(t)).toBe(t));
  it('되풀이한 말을 줄인다', () => expect(tidySpeech('네 알겠습니다. 감사합니다. 감사합니다. 감사합니다. 감사합니다. 감사합니다.')).toBe('네 알겠습니다. 감사합니다.'));
  it('큰 금액의 0은 줄이지 않는다', () => expect(tidySpeech('1000000000원')).toBe('1000000000원'));
});

it('녹음 파일 이름', () => {
  expect(['통화.m4a', 'a.MP3', '음성.amr'].every(isAudioName)).toBe(true);
  expect(['a.mp3.apk', '문서.pdf', 'm4a'].some(isAudioName)).toBe(false);
});

describe('retryHalves', () => {
  // 1초 말하고 0.5초 쉬기를 되풀이하는 9초
  const talk = Float32Array.from({ length: 9 * SAMPLE_RATE }, (_, i) => ((i / SAMPLE_RATE) % 1.5 < 1 ? Math.sin(i) * 0.3 : 0));
  it('소리에 견줘 글이 너무 짧으면 조용한 곳에서 나눈다', () => {
    const halves = retryHalves(talk, '카드사입니다.')!;
    expect(halves[0].length + halves[1].length).toBe(talk.length);
    expect((halves[0].length / SAMPLE_RATE) % 1.5).toBeGreaterThan(1);
  });
  it('제대로 받아썼거나 짧은 소리면 그대로 둔다', () => {
    expect(retryHalves(talk, '고객님 대출 만기가 다음 달 십오 일입니다 지점에 방문해 주세요')).toBeNull();
    expect(retryHalves(talk.subarray(0, 3 * SAMPLE_RATE), '네')).toBeNull();
    expect(retryHalves(new Float32Array(9 * SAMPLE_RATE), '')).toBeNull();
  });
});

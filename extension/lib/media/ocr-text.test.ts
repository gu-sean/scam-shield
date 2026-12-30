import jsQR from 'jsqr';
import { describe, expect, it } from 'vitest';
import { maskText } from '../text/mask';
import { densest, inkiness, NO_INK, looksLikeTransferProof, MAX_PIXELS, ocrScale, qrUrl, tidyOcr } from './ocr-text';

describe('읽은 글 다듬기', () => {
  it('빈 줄과 겹친 칸을 지운다', () => expect(tidyOcr('  안녕   하세요 \n\n \n반가워요\n')).toBe('안녕 하세요\n반가워요'));

  it('말풍선 폭에서 꺾인 주소를 잇는다', () => {
    expect(tidyOcr('본인 인증이 필요합니다 gift-ka\nkao.shop')).toBe('본인 인증이 필요합니다 gift-kakao.shop');
    expect(tidyOcr('확인하세요 https://police-\nfine.top/a 바로가기')).toBe('확인하세요 https://police-fine.top/a 바로가기');
  });

  it('폭에서 꺾인 한글 낱말을 잇고, 짧은 줄은 그대로 둔다', () => {
    expect(tidyOcr('이번 주 급등주 공개 수익 카톡 오\n픈채팅 참여')).toBe('이번 주 급등주 공개 수익 카톡 오픈채팅 참여');
    expect(tidyOcr('엄마\n나 폰 고장났어 이 번호로 연락해')).toBe('엄마\n나 폰 고장났어 이 번호로 연락해');
  });

  it('말이 끝난 줄에는 다음 말풍선을 붙이지 않는다', () =>
    expect(tidyOcr('코인으로 하루에 200만원 벌어요\n같이 해요 제가 가르쳐 줄게요\n관심 있으면 플랫폼 알려줄게요')).toBe(
      '코인으로 하루에 200만원 벌어요\n같이 해요 제가 가르쳐 줄게요\n관심 있으면 플랫폼 알려줄게요',
    ));

  it('보낸 시각은 앞말에 붙이지 않는다', () =>
    expect(tidyOcr('국가안전계좌로 자금을 옮기셔야 합니다\n오후 3:12')).toBe('국가안전계좌로 자금을 옮기셔야 합니다\n오후 3:12'));

  it.each([
    ['엄마 나 폰 고장나서 이 번호로 연락해 010-09\n21-0883 급해', '0921'],
    ['엄마 나 폰 고장나서 이 번호로 연락해 01\n0-0778-5986 급해', '0778'],
    ['택배 기사입니다 부재중이라 010-9720-8\n273 로 전화 주세요', '9720'],
    ['입금 계좌 국민은행 303067-39-\n481330 김철수 입니다', '481330'],
  ])('꺾인 번호도 가려진다 %j', (raw, secret) => expect(maskText(tidyOcr(raw))).not.toContain(secret));

  it('꺾인 주소가 아니면 잇지 않는다', () => {
    expect(tidyOcr('OK\nnaver.com 에서 확인하면 됩니다')).toBe('OK\nnaver.com 에서 확인하면 됩니다'); // 앞줄이 짧음
    expect(tidyOcr('여기로 들어오세요 naver.com\nabc.top 말고요')).toBe('여기로 들어오세요 naver.com\nabc.top 말고요');
    expect(tidyOcr('회의는 3시 B2\n1층 아닙니다')).toBe('회의는 3시 B2\n1층 아닙니다');
  });

  it.each(['010 - 1234 - 5678', '01O-1234-5678', '0l0 1234 5678', '010—1234—5678', '010-1234- 5678', '01012345678'])(
    '번호 %s 를 가릴 수 있게 맞춘다',
    (n) => expect(maskText(tidyOcr(`이 번호로 ${n}로 연락해`))).toBe('이 번호로 010-****-5678로 연락해'),
  );

  it('주소 속 글자는 바꾸지 않는다', () => expect(tidyOcr('bit.ly/O1OlI2345678')).toBe('bit.ly/O1OlI2345678'));
});

describe('송금 확인 캡처', () => {
  it.each(['이체 완료\n받는 분 김철수\n금액 350,000원\n국민은행', '김철수님에게\n50,000원을 보냈습니다\n토스뱅크', '입금확인증 예금주 홍길동 1,200,000원'])(
    '%j', (t) => expect(looksLikeTransferProof(t)).toBe(true));
  it.each(['엄마 나 폰 고장나서 50만원만 보내줘', '입금했습니다 확인 부탁드려요', '은행 계좌로 30,000원 보내 주세요', ''])(
    '아님 %j', (t) => expect(looksLikeTransferProof(t)).toBe(false));
});

describe('QR', () => {
  // 25x25 QR 그림 (https://naevr-login.localhost/)
  const ROWS =
    '1fcfe7f 1046b41 175025d 174b65d 174ee5d 1047741 1fd557f 10900 1df0fc4 1f091c1 8c4947 131db12 1fe7bcb a0d1c9 10f50e7 ea2b12 1553bf8 1131b 1fd9b5b 105bf1b 175f9fa 1745b3c 1750d91 1056d1a 1fd5b23'.split(' ');
  it('그림에서 주소를 읽는다', () => {
    const cell = 6;
    const size = (25 + 8) * cell;
    const px = new Uint8ClampedArray(size * size * 4).fill(255);
    ROWS.forEach((row, r) => {
      [...parseInt(row, 16).toString(2).padStart(25, '0')].forEach((bit, c) => {
        if (bit === '0') return;
        for (let y = 0; y < cell; y++)
          for (let x = 0; x < cell; x++) px.fill(0, (((r + 4) * cell + y) * size + (c + 4) * cell + x) * 4, (((r + 4) * cell + y) * size + (c + 4) * cell + x) * 4 + 3);
      });
    });
    expect(qrUrl(jsQR(px, size, size)?.data ?? '')).toBe('https://naevr-login.localhost/');
  });
  it('웹 주소만 검사한다', () => {
    expect(qrUrl('pay.evil.top/a')).toBe('http://pay.evil.top/a');
    expect(qrUrl('https://a.top/b?c=1#token')).toBe('https://a.top/b?c=1');
    for (const v of ['WIFI:S:home;T:WPA;P:1234;;', 'javascript:alert(1)', 'tel:01012345678', '안녕하세요']) expect(qrUrl(v)).toBeNull();
  });
});

describe('사진 크기 맞추기', () => {
  it.each<[number, number, number]>([[400, 300, 4], [720, 1280, 2], [1080, 2340, 1], [4000, 3000, 0.5]])('%i×%i → %f배', (w, h, f) =>
    expect(ocrScale(w, h)).toBe(f));
  it('아주 긴 캡처는 메모리를 넘지 않게 줄인다', () => {
    const f = ocrScale(1080, 60_000);
    expect(1080 * 60_000 * f * f).toBeLessThanOrEqual(MAX_PIXELS + 1);
  });
});

describe('inkiness', () => {
  const [W, H] = [400, 300];
  const draw = (dark: (x: number, y: number) => boolean) => Uint8Array.from({ length: W * H }, (_, i) => (dark(i % W, Math.floor(i / W)) ? 40 : 230));
  it('빈 화면·색 번짐·네모 그림은 글이 없다고 본다', () => {
    expect(inkiness(draw(() => false), W, H)).toBe(0);
    expect(inkiness(Uint8Array.from({ length: W * H }, (_, i) => ((i % W) * 255) / W), W, H)).toBeLessThan(NO_INK);
    expect(inkiness(draw((x, y) => x > 110 && x < 290 && y > 110 && y < 210), W, H)).toBeLessThan(NO_INK);
  });
  it('작은 글자 한 줄만 있어도 글이 있다고 본다', () => {
    const letters = draw((x, y) => x > 100 && x < 200 && y > 100 && y < 120 && ((x >> 2) % 3 === 0 || (y >> 2) % 3 === 0));
    expect(inkiness(letters, W, H)).toBeGreaterThan(NO_INK);
  });
});

describe('densest', () => {
  it('글자가 몰린 구석을 고르고, 그림 밖으로 나가지 않는다', () => {
    const [W, H] = [1600, 1200];
    const g = new Uint8Array(W * H).fill(255);
    for (let y = 900; y < 1150; y += 1) for (let x = 1200; x < 1550; x += 1) if ((x >> 2) % 2) g[y * W + x] = 0;
    const [x, y] = densest(g, W, H, 600, 600);
    expect(x + 600).toBeGreaterThanOrEqual(1550);
    expect(y + 600).toBeGreaterThanOrEqual(1150);
    expect(x + 600).toBeLessThanOrEqual(W);
    expect(y + 600).toBeLessThanOrEqual(H);
    expect(densest(g, W, H, W, H)).toEqual([0, 0]);
  });
});

import jsQR from 'jsqr';
import { describe, expect, it } from 'vitest';
import { qrMarks, readQrs } from './qr';

// 줄마다 16진수. scripts/e2e.mjs와 같은 그림
const FAKE =
  '1fcfe7f 1046b41 175025d 174b65d 174ee5d 1047741 1fd557f 10900 1df0fc4 1f091c1 8c4947 131db12 1fe7bcb a0d1c9 10f50e7 ea2b12 1553bf8 1131b 1fd9b5b 105bf1b 175f9fa 1745b3c 1750d91 1056d1a 1fd5b23'.split(' ');
const REAL =
  '1fc87f 104441 175e5d 174e5d 17485d 104041 1fd57f 1b00 1df6c4 15b371 56d97 143312 ef528 1173 1fdb17 105830 175f09 174b98 175bd5 105f12 1fd39b'.split(' ');
const FAKE_URL = 'https://naevr-login.localhost/';
const REAL_URL = 'https://naver.com';

const W = 900;
const H = 560;
type Placed = [rows: string[], x: number, y: number, unit: number];

/** 흰 종이에 QR을 놓고, 기울이고 그림자와 잡티를 넣음 */
function photo(placed: Placed[], tilt = 0, shade = false, noise = 0): Uint8ClampedArray {
  const [cos, sin] = [Math.cos((tilt * Math.PI) / 180), Math.sin((tilt * Math.PI) / 180)];
  const out = new Uint8ClampedArray(W * H * 4).fill(255);
  let seed = 7;
  for (let y = 0; y < H; y++)
    for (let x = 0; x < W; x++) {
      const px = Math.round((x - W / 2) * cos + (y - H / 2) * sin + W / 2);
      const py = Math.round((y - H / 2) * cos - (x - W / 2) * sin + H / 2);
      const black = placed.some(([rows, left, top, unit]) => {
        const c = Math.floor((px - left) / unit);
        const r = Math.floor((py - top) / unit);
        return c >= 0 && r >= 0 && c < rows.length && r < rows.length && (parseInt(rows[r]!, 16) >> (rows.length - 1 - c)) & 1;
      });
      seed = (seed * 1103515245 + 12345) % 0x80000000;
      const light = (black ? 0 : 255) * (shade ? 0.35 + (0.6 * x) / W : 1) + (seed / 0x80000000 - 0.5) * noise;
      out.fill(light, (y * W + x) * 4, (y * W + x) * 4 + 3);
    }
  return out;
}
const read = async (rgba: Uint8ClampedArray) => [...new Set((await readQrs(jsQR, rgba, W, H)).map((q) => q.data))].sort();

describe('사진 속 QR 코드', () => {
  const both: Placed[] = [
    [REAL, 60, 150, 12],
    [FAKE, 500, 130, 12],
  ];
  it.each([
    ['그대로', 0, false, 0],
    ['기울어짐', 8, false, 0],
    ['그림자', 0, true, 0],
    ['그림자·기울기·잡티', 4, true, 30],
  ] as const)('나란히 있는 둘을 모두 읽는다: %s', async (_, tilt, shade, noise) => {
    expect(await read(photo(both, tilt, shade, noise))).toEqual([FAKE_URL, REAL_URL]);
  });

  it('크기가 달라도 모두 읽는다', async () => {
    expect(await read(photo([[REAL, 40, 40, 16], [FAKE, 620, 330, 7]]))).toEqual([FAKE_URL, REAL_URL]);
  });

  it('하나만 있으면 하나, 없으면 빈 목록', async () => {
    expect(await read(photo([[FAKE, 300, 120, 12]]))).toEqual([FAKE_URL]);
    expect(await read(photo([]))).toEqual([]);
  });

  it('보이는 차례대로 번호를 매길 수 있게 왼쪽부터 돌려준다', async () => {
    const marks = qrMarks(await readQrs(jsQR, photo([both[1]!, both[0]!]), W, H), W, H);
    expect(marks.map((m) => m.data)).toEqual([REAL_URL, FAKE_URL]);
    expect(marks[0]!.x).toBeCloseTo((60 + 21 * 6) / W, 1);
    // 나란한 둘의 높이가 조금 달라도 같은 줄
    for (const top of [40, 90, 150, 220]) {
      const row: Placed[] = [[REAL, 60, top + 12, 12], [FAKE, 500, top - 12, 12]];
      expect(qrMarks(await readQrs(jsQR, photo(row), W, H), W, H).map((m) => m.data)).toEqual([REAL_URL, FAKE_URL]);
    }
    const at = (data: string, x: number, y: number) => ({ data, corners: Array(4).fill({ x, y }) });
    expect(qrMarks([at('아래', 10, 90), at('위', 50, 10), at('위', 51, 11), at('', 5, 5)], 100, 100).map((m) => m.data)).toEqual(['위', '아래']);
  });

  it('검은 바탕에 흰 QR도 읽는다', async () => {
    const dark = photo([[FAKE, 300, 120, 12]]);
    for (let i = 0; i < dark.length; i++) if (i % 4 < 3) dark[i] = 255 - dark[i]!;
    expect(await read(dark)).toEqual([FAKE_URL]);
  });

  it('글이나 잔무늬가 빽빽한 사진을 통째로 해독기에 넘기지 않는다', async () => {
    let biggest = 0;
    const spy: typeof jsQR = (_, w, h) => ((biggest = Math.max(biggest, w * h)), null);
    const [w, h] = [2400, 1800];
    await readQrs(spy, new Uint8ClampedArray(w * h * 4).map((_, i) => ((i >> 2) * 7919) % 251), w, h);
    expect(biggest).toBeLessThan(1_000_000);
  });

  it('느린 컴퓨터에서도 빠뜨리지 않고, 멈추라면 멈춘다', async () => {
    const real = Date.now;
    let clock = real();
    Date.now = () => (clock += 5_000);
    try {
      expect(await read(photo(both))).toEqual([FAKE_URL, REAL_URL]);
    } finally {
      Date.now = real;
    }
    expect(await readQrs(jsQR, photo(both), W, H, AbortSignal.abort())).toEqual([]);
  });

  it('글자로 잘못 읽지 않게 지울 자리를 사진의 좌표로 알려 준다', async () => {
    const found = (await readQrs(jsQR, photo(both), W, H)).find((q) => q.data === FAKE_URL)!;
    const [a, , c] = found.corners;
    for (const [got, want] of [[a!.x, 500], [a!.y, 130], [c!.x, 800], [c!.y, 430]] as const) expect(Math.abs(got - want)).toBeLessThan(8);
  });
});

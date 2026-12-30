import { describe, expect, it } from 'vitest';
import { flatten, type Gray, stackLines, type Stacked } from './ocr-flat';

/** 말풍선 두 개: 회색 바탕에 검은 글자, 파란 바탕(밝기 100)에 흰 글자. 글자는 가로·세로 획으로 흉내 냄 */
function chat(letter = 40): Gray {
  const width = letter * 24;
  const height = letter * 8;
  const data = new Uint8ClampedArray(width * height).fill(255);
  const fill = (x: number, y: number, w: number, h: number, v: number) => {
    for (let yy = y; yy < y + h; yy++) data.fill(v, yy * width + x, yy * width + x + w);
  };
  const stroke = Math.max(2, Math.round(letter / 10));
  const bubble = (x: number, y: number, back: number, ink: number) => {
    fill(x, y, letter * 10, letter * 2, back);
    for (let i = 0; i < 7; i++) {
      const at = x + letter + Math.round(i * letter * 1.15);
      const top = y + Math.round(letter / 2);
      fill(at, top, stroke, letter, ink);
      fill(at, top, Math.round(letter * 0.8), stroke, ink);
      fill(at, top + letter - stroke, Math.round(letter * 0.8), stroke, ink);
    }
  };
  bubble(letter, letter, 230, 0);
  bubble(letter * 13, letter * 5, 100, 255);
  return { data, width, height };
}
const dark = (g: Gray) => g.data.reduce((n, v) => n + (v < 128 ? 1 : 0), 0) / g.data.length;

describe('캡처를 한 줄씩 쌓기', () => {
  it('색 말풍선의 흰 글자도 검은 글자로 바꾸고 배경은 남기지 않는다', () => {
    const flat = flatten(chat(), 4);
    const at = (x: number, y: number) => flat.data[y * flat.width + x]!;
    expect(at(40 + 40 + 1, 40 + 40)).toBeLessThan(60); // 회색 말풍선의 검은 획
    expect(at(40 * 13 + 40 + 1, 40 * 5 + 40)).toBeLessThan(60); // 파란 말풍선의 흰 획
    expect(at(40 * 13 + 10, 40 * 5 + 40)).toBeGreaterThan(240); // 파란 말풍선의 바탕
    expect(at(5, 5)).toBe(255);
  });

  it.each([15, 40, 90])('글자 높이가 %i점이어도 두 줄을 찾아 같은 크기로 쌓는다', (letter) => {
    const out = stackLines(chat(letter)) as Stacked;
    expect(out.size).toBeGreaterThan(letter * 0.8);
    expect(out.size).toBeLessThan(letter * 1.3);
    expect(out.height).toBeGreaterThan(130);
    expect(out.height).toBeLessThan(260); // 두 줄
    expect(dark(out)).toBeGreaterThan(0.02);
    expect(dark(out)).toBeLessThan(0.3);
  });

  it('글이 없으면 null', () => {
    expect(stackLines({ data: new Uint8ClampedArray(300 * 200).fill(200), width: 300, height: 200 })).toBeNull();
    expect(stackLines({ data: new Uint8ClampedArray(1).fill(0), width: 1, height: 1 })).toBeNull();
  });
});

it('글자처럼 잘게 찍힌 무늬는 잔무늬로 가른다', () => {
  const [width, height] = [1200, 1200];
  let seed = 7;
  const dots = Array.from({ length: 200 * 200 }, () => ((seed = (seed * 48271) % 2147483647) % 2 ? 20 : 235));
  const data = Uint8ClampedArray.from({ length: width * height }, (_, i) => dots[Math.floor(i / width / 6) * 200 + Math.floor((i % width) / 6)]!);
  expect(stackLines({ data, width, height })).toBe('noise');
});

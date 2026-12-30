/**
 * 사진 속 QR 코드를 모두 읽음. jsQR에 사진을 통째로 넘기면 하나만 찾거나 못 찾고, 글이 빽빽한 큰 사진에서는 1분 가까이 화면이 굳음
 * 모서리 무늬(검정·흰색이 1:1:3:1:1)를 모두 찾아, 직각을 이루는 셋씩 떼어 흑백으로 바꿔 넘김
 */
import type jsQR from 'jsqr';
import type { Box } from './ocr-flat';

export interface Qr {
  data: string;
  /** 사진에서의 네 모서리. 차례로 이으면 네모 */
  corners: { x: number; y: number }[];
}

interface Finder {
  x: number;
  y: number;
  /** 네모 한 칸의 크기 */
  unit: number;
}

/** 자리와 그 안의 네모 한 칸 크기, 세 모서리 무늬 */
type Spot = Box & { unit: number; corners: Finder[] };

/** 무늬가 많은 사진에서 오래 걸리지 않게 함 */
const MAX_SPOTS = 12;
const MAX_SEEN = 400;
/** 해독에 넉넉한 네모 한 칸의 크기. 더 크면 줄여서 넘김 */
const ENOUGH = 8;
/** 모서리 무늬를 못 짝지었을 때 통째로 넘기는 크기 */
const WHOLE = 800;
const MAX_FINDERS = 40;

/** 둘레보다 어두운 점. 그림자가 진 사진도 있어 한 가지 밝기로 가르지 않음 */
function darkDots(rgba: Uint8ClampedArray, w: number, h: number): Uint8Array {
  // 큰 사진에서는 32비트를 넘지만, 넘친 만큼은 뺄 때 서로 지워짐
  const sums = new Uint32Array((w + 1) * (h + 1));
  for (let y = 0, i = 0, at = w + 2; y < h; y++, at++) {
    let row = 0;
    for (let x = 0; x < w; x++, i += 4, at++) {
      row += rgba[i]!;
      sums[at] = sums[at - w - 1]! + row;
    }
  }
  const out = new Uint8Array(w * h);
  const r = Math.max(8, Math.round(Math.min(w, h) / 8));
  for (let y = 0, i = 0; y < h; y++) {
    const top = Math.max(0, y - r) * (w + 1);
    const bottom = Math.min(h, y + r) * (w + 1);
    const tall = (bottom - top) / (w + 1);
    for (let x = 0; x < w; x++, i++) {
      const left = x < r ? 0 : x - r;
      const right = x + r > w ? w : x + r;
      const sum = (sums[bottom + right]! - sums[bottom + left]! - sums[top + right]! + sums[top + left]!) >>> 0;
      if (rgba[i * 4]! * (right - left) * tall < sum * 0.85) out[i] = 1;
    }
  }
  return out;
}

/** 가운데 점에서 양쪽으로 나가며 1:1:3:1:1인지 봄. 맞으면 가운데의 어긋남과 칸 크기 */
function across(dark: Uint8Array, at: number, step: number, room: [number, number]): { shift: number; unit: number } | null {
  const runs = [0, 0].map((_, side) => {
    const dir = side ? step : -step;
    const lengths = [0, 0, 0];
    let i = at;
    let left = room[side]!;
    for (let k = 0; k < 3; k++)
      while (left >= 0 && dark[i] === (k === 1 ? 0 : 1)) {
        lengths[k]!++;
        i += dir;
        left--;
      }
    return lengths;
  });
  const [a, b] = runs as [number[], number[]];
  const middle = a[0]! + b[0]! - 1;
  const unit = (middle + a[1]! + a[2]! + b[1]! + b[2]!) / 7;
  const ok = unit >= 1.5 && Math.abs(middle - unit * 3) < unit * 1.5 && [a[1]!, a[2]!, b[1]!, b[2]!].every((n) => Math.abs(n - unit) < unit * 0.7);
  return ok ? { shift: (b[0]! - a[0]!) / 2, unit } : null;
}

function finders(dark: Uint8Array, w: number, h: number): Finder[] {
  const out: (Finder & { seen: number })[] = [];
  for (let y = 0; y < h && out.length < MAX_SEEN; y += 2) {
    let start = 0;
    for (let x = 1; x <= w; x++) {
      if (x < w && dark[y * w + x] === dark[y * w + start]) continue;
      if (dark[y * w + start] && x - start >= 4) {
        const mid = (start + x - 1) >> 1;
        const flat = across(dark, y * w + mid, 1, [mid, w - 1 - mid]);
        const tall = flat && across(dark, y * w + mid, w, [y, h - 1 - y]);
        if (flat && tall && Math.max(flat.unit, tall.unit) < Math.min(flat.unit, tall.unit) * 1.5) {
          const now = { x: mid + flat.shift, y: y + tall.shift, unit: (flat.unit + tall.unit) / 2 };
          const same = out.find((f) => Math.hypot(f.x - now.x, f.y - now.y) < f.unit * 3);
          if (same) same.seen++;
          else out.push({ ...now, seen: 1 });
        }
      }
      start = x;
    }
  }
  // 진짜 무늬는 이웃한 줄에서도 보임. 한 줄에서만 보인 것은 잔무늬
  return out.filter((f) => f.seen > 1).sort((a, b) => b.seen - a.seen).slice(0, MAX_FINDERS);
}

/** QR 코드로 보이는 자리. 그럴듯한 것부터 */
function qrSpots(dark: Uint8Array, w: number, h: number): Spot[] {
  const found = finders(dark, w, h);
  const spots: (Spot & { odd: number })[] = [];
  for (const corner of found)
    for (const [i, b] of found.entries())
      for (const c of found.slice(i + 1)) {
        if (b === corner || c === corner) continue;
        const [bx, by, cx, cy] = [b.x - corner.x, b.y - corner.y, c.x - corner.x, c.y - corner.y];
        const [long, short] = [Math.hypot(bx, by), Math.hypot(cx, cy)].sort((p, q) => q - p) as [number, number];
        const units = [corner.unit, b.unit, c.unit];
        const unit = (units[0]! + units[1]! + units[2]!) / 3;
        const skew = Math.abs(bx * cx + by * cy) / (long * short);
        if (short < unit * 11 || long > short * 1.3 || skew > 0.25 || Math.max(...units) > Math.min(...units) * 1.5) continue;
        const xs = [corner.x, b.x, c.x, b.x + cx];
        const ys = [corner.y, b.y, c.y, b.y + cy];
        const pad = unit * 6; // 무늬의 절반(3.5칸)과 둘레의 여백
        const x = Math.max(0, Math.floor(Math.min(...xs) - pad));
        const y = Math.max(0, Math.floor(Math.min(...ys) - pad));
        spots.push({
          x,
          y,
          w: Math.min(w, Math.ceil(Math.max(...xs) + pad)) - x,
          h: Math.min(h, Math.ceil(Math.max(...ys) + pad)) - y,
          unit,
          corners: [corner, b, c],
          odd: skew + long / short + Math.max(...units) / Math.min(...units) + long / unit / 100,
        });
      }
  // 무늬가 넘치면 잔무늬 사진임. 그럴듯한 몇 곳만 봄
  return spots.sort((a, b) => a.odd - b.odd).slice(0, found.length < MAX_FINDERS ? MAX_SPOTS : 3).map(({ odd: _, ...box }) => box);
}

/** 흑백으로 바꾼 조각. 잡티와 그림자가 사라져 더 잘 읽힘 */
function piece(dark: Uint8Array, w: number, box: Box, step: number): { rgba: Uint8ClampedArray; w: number; h: number } {
  const [cols, rows] = [Math.ceil(box.w / step), Math.ceil(box.h / step)];
  const rgba = new Uint8ClampedArray(cols * rows * 4).fill(255);
  for (let y = 0; y < rows; y++)
    for (let x = 0; x < cols; x++) {
      const o = (y * cols + x) * 4;
      if (dark[(box.y + y * step) * w + box.x + x * step]) rgba[o] = rgba[o + 1] = rgba[o + 2] = 0;
    }
  return { rgba, w: cols, h: rows };
}

/** 사진 속 QR 하나. x, y는 가운데 자리 (사진 크기에 대한 비율) */
export interface QrMark {
  data: string;
  x: number;
  y: number;
}

/** 위에서 아래로, 같은 줄이면 왼쪽부터. 한 자리에서 두 번 읽은 것은 하나로 */
export function qrMarks(codes: Qr[], w: number, h: number): QrMark[] {
  const marks: (QrMark & { half: number })[] = [];
  for (const { data, corners } of codes) {
    const ys = corners.map((p) => p.y);
    const x = corners.reduce((sum, p) => sum + p.x, 0) / 4 / w;
    const y = ys.reduce((sum, v) => sum + v, 0) / 4 / h;
    const half = (Math.max(...ys) - Math.min(...ys)) / 2 / h;
    if (data && !marks.some((m) => m.data === data && Math.hypot(m.x - x, m.y - y) < 0.04)) marks.push({ data, x, y, half });
  }
  marks.sort((a, b) => a.y - b.y);
  const rows: (typeof marks)[] = [];
  for (const m of marks) {
    const first = rows.at(-1)?.[0];
    if (first && m.y - first.y < Math.max(first.half, m.half)) rows.at(-1)!.push(m);
    else rows.push([m]);
  }
  return rows.flatMap((row) => row.sort((a, b) => a.x - b.x)).map(({ data, x, y }) => ({ data, x, y }));
}

const inside = (qr: Qr, x: number, y: number) => {
  const [xs, ys] = [qr.corners.map((p) => p.x), qr.corners.map((p) => p.y)];
  return x > Math.min(...xs) && x < Math.max(...xs) && y > Math.min(...ys) && y < Math.max(...ys);
};

/** 느린 컴퓨터에서 QR을 말없이 빠뜨리지 않게 시간으로 끊지 않음. 대신 하나 읽을 때마다 쉬어 "그만 읽기"를 누를 수 있게 함 */
export async function readQrs(decode: typeof jsQR, rgba: Uint8ClampedArray, w: number, h: number, signal?: AbortSignal): Promise<Qr[]> {
  const out: Qr[] = [];
  const look = (dark: Uint8Array, box: Box, step: number) => {
    const small = piece(dark, w, box, step);
    const found = decode(small.rgba, small.w, small.h, { inversionAttempts: 'dontInvert' });
    if (!found) return;
    const { topLeftCorner, topRightCorner, bottomRightCorner, bottomLeftCorner } = found.location;
    const corners = [topLeftCorner, topRightCorner, bottomRightCorner, bottomLeftCorner];
    out.push({ data: found.data, corners: corners.map((p) => ({ x: p.x * step + box.x, y: p.y * step + box.y })) });
  };
  const dark = darkDots(rgba, w, h);
  // 검은 바탕에 흰 QR도 있음
  for (const white of [false, true]) {
    const dots = white ? dark.map((d) => d ^ 1) : dark;
    for (const spot of qrSpots(dots, w, h)) {
      // 이웃한 QR끼리 모서리가 섞인 자리
      if (spot.corners.some((c) => out.some((qr) => inside(qr, c.x, c.y)))) continue;
      await new Promise((resolve) => setTimeout(resolve));
      if (signal?.aborted) return out;
      look(dots, spot, Math.max(1, Math.floor(spot.unit / ENOUGH)));
    }
    if (out.length) return out;
  }
  look(dark, { x: 0, y: 0, w, h }, Math.max(1, Math.ceil(Math.max(w, h) / WHOLE)));
  return out;
}

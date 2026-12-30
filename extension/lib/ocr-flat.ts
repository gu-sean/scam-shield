/**
 * 캡처를 인식 엔진이 읽기 쉬운 그림으로 바꿈: 말풍선 배경을 하얗게 펴고, 말을 한 줄씩 찾아 같은 크기로 맞춰 차례로 쌓음
 * 그대로 읽히면 '흰 바탕 검은 글자'와 '파란 말풍선 흰 글자'가 섞인 화면에서 한쪽 말을 통째로 빠뜨리고,
 * 좌우로 떨어진 말풍선이나 작은 글씨의 순서를 섞음
 */
export interface Gray {
  /** 한 점에 1바이트. 0이 검정 */
  data: Uint8ClampedArray;
  width: number;
  height: number;
}
/** size는 원래 글자 높이 */
export interface Stacked extends Gray {
  size: number;
}
export interface Box {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** 배경의 가운뎃값을 구하는 반지름(칸). 넓으면 말풍선의 둥근 모서리가 남고, 좁으면 굵은 글자가 배경이 됨 */
const RADIUS = 7;
/** 견줄 배경을 찾는 거리(칸) */
const REACH = 3;
/** 이보다 옅은 것은 얼룩으로 봄 */
const FAINT = 14;
const GAIN = 1.8;
/** 배경 차이가 이만큼이면 같은 배경으로 봄 (FAINT보다 작아야 얼룩이 남지 않음) */
const EVEN = 8;

/** 줄인 그림의 가운뎃값 (한 칸씩 옮겨 가며 세어 큰 사진도 빠름) */
function medians(small: Uint8Array, w: number, h: number, r: number): Uint8Array {
  const out = new Uint8Array(w * h);
  const count = new Int32Array(256);
  for (let y = 0; y < h; y++) {
    const top = Math.max(0, y - r);
    const bottom = Math.min(h - 1, y + r);
    count.fill(0);
    let below = 0; // median보다 어두운 칸 수
    let median = 0;
    // 창의 오른쪽에 새로 드는 세로줄을 더하고 왼쪽으로 나가는 줄을 뺌
    for (let x = -r; x < w; x++) {
      const enter = x + r;
      const leave = x - r - 1;
      if (enter < w)
        for (let k = top * w + enter; k <= bottom * w + enter; k += w) {
          const v = small[k]!;
          count[v]!++;
          if (v < median) below++;
        }
      if (leave >= 0)
        for (let k = top * w + leave; k <= bottom * w + leave; k += w) {
          const v = small[k]!;
          count[v]!--;
          if (v < median) below--;
        }
      if (x < 0) continue;
      const total = (Math.min(w - 1, enter) - Math.max(0, x - r) + 1) * (bottom - top + 1);
      const half = total >> 1;
      while (below > half) below -= count[--median]!;
      while (below + count[median]! <= half) below += count[median++]!;
      out[y * w + x] = median;
    }
  }
  return out;
}

/** 칸마다 둘레(REACH)의 가장 큰 값과 가장 작은 값의 차이 */
function ranges(back: Uint8Array, w: number, h: number): Uint8Array {
  const least = new Uint8Array(w * h);
  const most = new Uint8Array(w * h);
  const out = new Uint8Array(w * h);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      let low = 255;
      let high = 0;
      const end = y * w + Math.min(w - 1, x + REACH);
      for (let k = y * w + Math.max(0, x - REACH); k <= end; k++) {
        const v = back[k]!;
        if (v < low) low = v;
        if (v > high) high = v;
      }
      least[y * w + x] = low;
      most[y * w + x] = high;
    }
  for (let y = 0; y < h; y++) {
    const from = Math.max(0, y - REACH) * w;
    const to = Math.min(h - 1, y + REACH) * w;
    for (let x = 0; x < w; x++) {
      let low = 255;
      let high = 0;
      for (let k = from + x; k <= to + x; k += w) {
        if (least[k]! < low) low = least[k]!;
        if (most[k]! > high) high = most[k]!;
      }
      out[y * w + x] = high - low;
    }
  }
  return out;
}

/** 배경과의 차이 → 그릴 밝기. 점마다 계산하면 느려서 미리 셈 */
const SHADE = Uint8ClampedArray.from({ length: 256 }, (_, ink) => 255 - Math.max(0, ink - FAINT) * GAIN);

/** 흰 바탕 검은 글자로 바꿈. 글자는 배경보다 적으므로 둘레의 가운뎃값이 배경이고, 배경과 다른 만큼만 검게 그림 */
export function flatten({ data: gray, width, height }: Gray, cell: number): Gray {
  const w = Math.ceil(width / cell);
  const h = Math.ceil(height / cell);
  const mid = cell >> 1;
  const small = new Uint8Array(w * h);
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++)
      small[y * w + x] = gray[Math.min(height - 1, y * cell + mid) * width + Math.min(width - 1, x * cell + mid)]!;
  const back = medians(small, w, h, RADIUS);
  const data = new Uint8ClampedArray(width * height);
  const near = new Uint8Array((REACH * 2 + 1) ** 2);
  const taken = new Uint8Array(256 + 4); // near에 든 밝기와 2 이내인 밝기 (두 칸 밀어 적음)
  // 둘레의 배경이 거의 같은 칸(대부분)은 한 번만 견줌. 카메라로 찍은 사진은 배경이 조금씩 달라 이 구별이 없으면 10초 넘게 걸림
  const range = ranges(back, w, h);
  for (let cy = 0; cy < h; cy++) {
    const yEnd = Math.min(height, (cy + 1) * cell);
    for (let cx = 0; cx < w; cx++) {
      // 말풍선 테두리에서는 안쪽과 바깥쪽 배경이 다 가까이 있음. 가장 비슷한 배경과 견주면 테두리가 사라짐
      const cellAt = cy * w + cx;
      const xEnd = Math.min(width, (cx + 1) * cell);
      if (range[cellAt]! <= EVEN) {
        const b = back[cellAt]!;
        for (let y = cy * cell; y < yEnd; y++)
          for (let at = y * width + cx * cell; at < y * width + xEnd; at++) data[at] = SHADE[Math.abs(gray[at]! - b)]!;
        continue;
      }
      let count = 0;
      let low = 255;
      let high = 0;
      const left = Math.max(0, cx - REACH);
      const right = Math.min(w - 1, cx + REACH);
      for (let y = Math.max(0, cy - REACH); y <= Math.min(h - 1, cy + REACH); y++)
        for (let k = y * w + left; k <= y * w + right; k++) {
          const b = back[k]!;
          if (taken[b + 2]) continue;
          near[count++] = b;
          taken[b] = taken[b + 1] = taken[b + 2] = taken[b + 3] = taken[b + 4] = 1;
        }
      for (let k = 0; k < count; k++) taken.fill(0, near[k]!, near[k]! + 5);
      // 바로 옆 두 배경 사이의 밝기는 확대하며 번진 테두리
      for (let y = Math.max(0, cy - 1); y <= Math.min(h - 1, cy + 1); y++)
        for (let x = Math.max(0, cx - 1); x <= Math.min(w - 1, cx + 1); x++) {
          const b = back[y * w + x]!;
          if (b < low) low = b;
          if (b > high) high = b;
        }
      for (let y = cy * cell; y < yEnd; y++)
        for (let at = y * width + cx * cell; at < y * width + xEnd; at++) {
          const v = gray[at]!;
          let ink = v >= low && v <= high ? 0 : 255;
          for (let k = 0; k < count && ink > FAINT; k++) {
            const apart = Math.abs(v - near[k]!);
            if (apart < ink) ink = apart;
          }
          data[at] = SHADE[ink]!;
        }
    }
  }
  return { data, width, height };
}

/** 말 한 줄씩의 자리. size는 글자 높이 어림값 */
export function findLines({ data, width, height }: Gray, size: number): Box[] {
  const g = Math.max(1, Math.round(size / 10));
  const w = Math.ceil(width / g);
  const h = Math.ceil(height / g);
  const ink = new Uint8Array(w * h);
  for (let y = 0; y < height; y++)
    for (let x = 0; x < width; x++) if (data[y * width + x]! < 150) ink[((y / g) | 0) * w + ((x / g) | 0)] = 1;
  // 낱말 사이(글자 하나 폭)까지는 한 줄로 이음
  const gap = Math.round(size / g);
  for (let y = 0; y < h; y++) {
    let last = -Infinity;
    for (let x = 0; x < w; x++) {
      if (ink[y * w + x] !== 1) continue;
      if (x - last <= gap) for (let k = last + 1; k < x; k++) ink[y * w + k] = 2;
      last = x;
    }
  }
  const boxes: Box[] = [];
  const stack: number[] = [];
  for (let start = 0; start < ink.length; start++) {
    if (!ink[start]) continue;
    let [x0, y0, x1, y1] = [w, h, 0, 0];
    stack.push(start);
    ink[start] = 0;
    while (stack.length) {
      const at = stack.pop()!;
      const x = at % w;
      const y = (at / w) | 0;
      x0 = Math.min(x0, x);
      x1 = Math.max(x1, x);
      y0 = Math.min(y0, y);
      y1 = Math.max(y1, y);
      for (let yy = Math.max(0, y - 1); yy <= Math.min(h - 1, y + 1); yy++)
        for (let xx = Math.max(0, x - 1); xx <= Math.min(w - 1, x + 1); xx++) {
          const to = yy * w + xx;
          if (ink[to]) {
            ink[to] = 0;
            stack.push(to);
          }
        }
    }
    boxes.push({ x: x0 * g, y: y0 * g, w: (x1 - x0 + 1) * g, h: (y1 - y0 + 1) * g });
  }
  if (boxes.length > MAX_LINES * 2) return boxes; // 글이 아니라 무늬. 부르는 쪽에서 버림
  // 받침이나 마침표처럼 떨어진 조각을 제 줄에 붙임
  for (let again = true; again; ) {
    again = false;
    for (let i = 0; i < boxes.length && !again; i++)
      for (let j = i + 1; j < boxes.length && !again; j++) {
        const a = boxes[i]!;
        const b = boxes[j]!;
        const top = Math.min(a.y, b.y);
        const tall = Math.max(a.y + a.h, b.y + b.h) - top;
        const apart = Math.max(a.x, b.x) - Math.min(a.x + a.w, b.x + b.w);
        if (tall > size * 1.35 || apart > size) continue;
        const left = Math.min(a.x, b.x);
        boxes[i] = { x: left, y: top, w: Math.max(a.x + a.w, b.x + b.w) - left, h: tall };
        boxes.splice(j, 1);
        again = true;
      }
  }
  const lines = boxes.filter((b) => b.h >= size * 0.45 && b.w >= size * 0.3);
  // 위에서 아래로. 높이가 겹치면 같은 줄이므로 왼쪽부터
  const rows: Box[][] = [];
  for (const b of lines.sort((a, c) => a.y - c.y)) {
    const row = rows.find((r) => b.y + b.h / 2 < r[0]!.y + r[0]!.h && b.h < size * 2 && r[0]!.h < size * 2);
    if (row) row.push(b);
    else rows.push([b]);
  }
  return rows.flatMap((r) => r.sort((a, c) => a.x - c.x));
}

/** 줄 높이의 어림값: 긴 줄이 더 믿을 만하므로 폭만큼 무게를 둠 */
function lineHeight(boxes: Box[]): number {
  const sorted = [...boxes].sort((a, b) => a.h - b.h);
  const half = sorted.reduce((sum, b) => sum + b.w, 0) / 2;
  let sum = 0;
  return sorted.find((b) => (sum += b.w) >= half)?.h ?? 0;
}

/** 배경을 보는 창의 크기(칸 하나의 점 수). 글자 높이가 칸의 11배쯤일 때 잘 맞음 */
const CELLS = [2, 3, 4, 6, 8];
/** 가장 작은 창은 느려서, 글씨가 이보다 작거나 찾지 못했을 때만 씀 */
const TINY = 24;
const PER_CELL = 11;
/** 글자처럼 생겼는지: 검은 점이 0.13~0.4이고, 가로로 이어진 검은 토막이 짧음 (검게 칠해진 말풍선은 길음) */
function looksWritten({ data, width }: Gray, b: Box): boolean {
  let dark = 0;
  let runs = 0;
  let all = 0;
  for (let y = b.y; y < b.y + b.h; y += 2) {
    let before = false;
    for (let x = b.x; x < Math.min(width, b.x + b.w); x++) {
      const now = (data[y * width + x] ?? 255) < 150;
      all++;
      if (now) dark++;
      if (now && !before) runs++;
      before = now;
    }
  }
  return dark > all * 0.13 && dark < all * 0.4 && dark / runs < b.h * 0.4;
}

const LINE = 50; // 쌓을 때의 글자 높이
const SPACE = 30;
/** 이보다 많으면 글이 아니라 무늬나 사진임 */
const MAX_LINES = 400;

/** 그림을 덮은 글자 같은 칸의 비율. 잔무늬는 빈틈없이 덮임. 여백 없이 빽빽한 글도 그럴 수 있어, 부르는 쪽에서 한 번은 읽어 봄 */
export function covered({ data, width, height }: Gray): number {
  const SIDE = 50;
  const cols = Math.ceil(width / SIDE);
  const across = new Uint16Array(cols * Math.ceil(height / SIDE));
  const down = new Uint16Array(across.length);
  for (let y = 0; y + 3 < height; y += 3)
    for (let x = 0; x + 3 < width; x += 3) {
      const at = y * width + x;
      const cell = Math.floor(y / SIDE) * cols + Math.floor(x / SIDE);
      if (Math.abs(data[at]! - data[at + 3]!) > 20) across[cell]!++;
      if (Math.abs(data[at]! - data[at + width * 3]!) > 20) down[cell]!++;
    }
  return across.reduce((n, a, i) => n + (Math.min(a, down[i]!) >= 20 ? 1 : 0), 0) / across.length;
}
/** 이보다 많이 덮였으면 줄을 찾지 않음 */
export const ALL_OVER = 0.7;

/** 말을 한 줄씩 쌓은 그림. 글로 보이는 줄을 찾지 못하면 null (원래 그림을 읽힘), 그러면서 조각만 수백 개이면 'noise'(잔무늬). size는 원래 글자 높이, hint는 미리 아는 글자 높이 */
export function stackLines(image: Gray, hint?: number): Stacked | 'noise' | null {
  if (covered(image) > ALL_OVER) return 'noise';
  let best = { width: 0, size: 0, flat: image };
  let crowded = 0;
  const attempt = (cell: number) => {
    // 작은 창 둘에서 다 조각만 수백 개면 잔무늬. 나머지 창은 보지 않음
    if (crowded >= 2 && !best.width) return;
    // 창이 그림만 하면 말풍선 여러 개가 한 덩어리로 보임
    if (cell > 1 && cell * (RADIUS * 2 + 1) >= Math.min(image.width, image.height)) return;
    if (hint && Math.abs(Math.log(hint / (cell * PER_CELL))) > 0.5) return;
    const flat = flatten(image, cell);
    const found = findLines(flat, cell * PER_CELL);
    if (found.length > MAX_LINES) {
      crowded++;
      return;
    }
    // 창이 글자보다 크면 말풍선 테두리가 섞이고(성김) 말풍선이 통째로 검어진다(빽빽함). 작으면 획의 부스러기만 남음
    // 창에 맞는 높이이고 글자만큼 검은 줄이 가장 긴 것이 맞는 크기. 비슷하면 작은 창이 테두리에 안전함
    const fit: Box[] = [];
    let width = 0;
    for (const b of found) {
      const like = looksWritten(flat, b) && b.h >= cell * PER_CELL * 0.6 && b.h <= cell * PER_CELL * 1.7;
      if (like) fit.push(b);
      width += like ? b.w : -b.w;
    }
    if (width > best.width * (cell === 1 ? 0.8 : 1.25)) best = { width, size: lineHeight(fit), flat };
  };
  CELLS.forEach(attempt);
  // 조각만 수백 개이고 글 같은 줄이 없으면 잔무늬. 가장 느린 창까지 볼 것 없음
  if (best.size < TINY && (best.width || !crowded)) attempt(1);
  const { size, flat } = best;
  if (!size) return crowded ? 'noise' : null;
  const lines = findLines(flat, size);
  if (!lines.length || lines.length > MAX_LINES) return null;
  const scale = LINE / size;
  const pad = Math.round(size * 0.15);
  const spots = lines.map((b) => ({ ...b, tw: Math.ceil((b.w + pad * 2) * scale), th: Math.ceil((b.h + pad * 2) * scale) }));
  const width = Math.max(...spots.map((s) => s.tw)) + SPACE * 2;
  const height = spots.reduce((sum, s) => sum + s.th + SPACE - 12, SPACE * 2);
  if (width * height > 40_000_000) return null;
  const out = new Uint8ClampedArray(width * height).fill(255);
  const { data, width: fw, height: fh } = flat;
  const at = (x: number, y: number) => (x < 0 || y < 0 || x >= fw || y >= fh ? 255 : data[y * fw + x]!);
  // 줄일 때는 여러 점의 평균을, 키울 때는 이웃한 네 점을 섞음
  const step = 1 / scale;
  const taps = Math.max(1, Math.round(step));
  let top = SPACE;
  for (const s of spots) {
    for (let y = 0; y < s.th; y++)
      for (let x = 0; x < s.tw; x++) {
        let sum = 0;
        for (let i = 0; i < taps; i++)
          for (let j = 0; j < taps; j++) {
            const sx = s.x - pad + (x + (j + 0.5) / taps) * step - 0.5;
            const sy = s.y - pad + (y + (i + 0.5) / taps) * step - 0.5;
            const x0 = Math.floor(sx);
            const y0 = Math.floor(sy);
            const fx = sx - x0;
            const fy = sy - y0;
            sum += (at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy;
          }
        out[(top + y) * width + SPACE + x] = sum / (taps * taps);
      }
    top += s.th + SPACE - 12;
  }
  return { data: out, width, height, size };
}

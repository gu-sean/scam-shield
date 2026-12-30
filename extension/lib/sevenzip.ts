/**
 * 7z 안의 파일 이름만 읽음. 내용은 풀지 않음
 * 이름 목록은 파일 끝에 있고 대개 LZMA로 눌려 있어, 목록을 푸는 데 필요한 만큼만 구현
 */
const MAX_LIST = 4 * 1024 * 1024;

class Reader {
  at = 0;
  private readonly b: Uint8Array;
  constructor(b: Uint8Array) {
    this.b = b;
  }
  byte(): number {
    if (this.at >= this.b.length) throw new Error('끝');
    return this.b[this.at++]!;
  }
  expect(...bytes: number[]) {
    for (const v of bytes) if (this.byte() !== v) throw new Error('다른 꼴');
  }
  /** 7z의 수: 첫 바이트의 앞쪽 1의 개수만큼 바이트가 더 옴 */
  num(): number {
    const first = this.byte();
    let value = 0;
    let mask = 0x80;
    for (let i = 0; i < 8; i++, mask >>= 1) {
      if (!(first & mask)) return value + (first & (mask - 1)) * 2 ** (8 * i);
      value += this.byte() * 2 ** (8 * i);
    }
    return value;
  }
}

/** LZMA로 눌린 자료를 풂. props는 5바이트, size는 푼 뒤의 크기 */
export function unlzma(input: Uint8Array, props: Uint8Array, size: number): Uint8Array {
  const d = props[0]!;
  if (d >= 225) throw new Error('다른 꼴');
  const lc = d % 9;
  const lp = Math.floor(d / 9) % 5;
  const pb = Math.floor(d / 45);
  const out = new Uint8Array(size);
  const fresh = (n: number) => new Uint16Array(n).fill(1024);
  let pos = 5;
  let range = 0xffffffff;
  let code = 0;
  for (let i = 1; i < 5; i++) code = ((code << 8) | input[i]!) >>> 0;
  const next = () => {
    if (range >= 0x1000000) return;
    if (pos > input.length + 4) throw new Error('끝');
    range = (range << 8) >>> 0;
    code = ((code << 8) | (input[pos++] ?? 0)) >>> 0;
  };
  const bit = (p: Uint16Array, i: number): number => {
    const bound = (range >>> 11) * p[i]!;
    let v = 0;
    if (code < bound) {
      range = bound;
      p[i]! += (2048 - p[i]!) >> 5;
    } else {
      range -= bound;
      code -= bound;
      p[i]! -= p[i]! >> 5;
      v = 1;
    }
    next();
    return v;
  };
  const tree = (p: Uint16Array, bits: number, base = 0): number => {
    let m = 1;
    for (let i = 0; i < bits; i++) m = (m << 1) | bit(p, base + m);
    return m - (1 << bits);
  };
  const reverse = (p: Uint16Array, bits: number, base = 0): number => {
    let m = 1;
    let v = 0;
    for (let i = 0; i < bits; i++) {
      const b = bit(p, base + m);
      m = (m << 1) | b;
      v |= b << i;
    }
    return v;
  };
  const lengths = () => {
    const choice = fresh(2);
    const low = fresh(16 << 3);
    const mid = fresh(16 << 3);
    const high = fresh(256);
    return (ps: number) =>
      !bit(choice, 0) ? tree(low, 3, ps << 3) : !bit(choice, 1) ? 8 + tree(mid, 3, ps << 3) : 16 + tree(high, 8);
  };
  const literal = fresh(0x300 << (lc + lp));
  const isMatch = fresh(12 << 4);
  const isRep = fresh(12);
  const isRep0 = fresh(12);
  const isRep1 = fresh(12);
  const isRep2 = fresh(12);
  const isRep0Long = fresh(12 << 4);
  const slots = fresh(4 << 6);
  const special = fresh(128);
  const align = fresh(16);
  const matchLength = lengths();
  const repLength = lengths();
  const rep = [0, 0, 0, 0];
  let state = 0;
  let at = 0;
  while (at < size) {
    const ps = at & ((1 << pb) - 1);
    if (!bit(isMatch, (state << 4) + ps)) {
      const before = at ? out[at - 1]! : 0;
      const base = 0x300 * (((at & ((1 << lp) - 1)) << lc) + (before >> (8 - lc)));
      let symbol = 1;
      if (state >= 7) {
        let match = out[at - rep[0]! - 1]!;
        while (symbol < 0x100) {
          const m = (match >> 7) & 1;
          match <<= 1;
          const b = bit(literal, base + ((1 + m) << 8) + symbol);
          symbol = (symbol << 1) | b;
          if (m !== b) break;
        }
      }
      while (symbol < 0x100) symbol = (symbol << 1) | bit(literal, base + symbol);
      out[at++] = symbol;
      state = state < 4 ? 0 : state < 10 ? state - 3 : state - 6;
      continue;
    }
    let length: number;
    if (bit(isRep, state)) {
      if (!bit(isRep0, state)) {
        if (!bit(isRep0Long, (state << 4) + ps)) {
          if (rep[0]! >= at) throw new Error('다른 꼴');
          out[at] = out[at - rep[0]! - 1]!;
          at++;
          state = state < 7 ? 9 : 11;
          continue;
        }
      } else {
        const which = !bit(isRep1, state) ? 1 : !bit(isRep2, state) ? 2 : 3;
        rep.unshift(rep.splice(which, 1)[0]!);
      }
      length = repLength(ps);
      state = state < 7 ? 8 : 11;
    } else {
      length = matchLength(ps);
      state = state < 7 ? 7 : 10;
      const slot = tree(slots, 6, Math.min(length, 3) << 6);
      let far = slot;
      if (slot >= 4) {
        const bits = (slot >> 1) - 1;
        far = (2 | (slot & 1)) * 2 ** bits;
        if (slot < 14) {
          far += reverse(special, bits, far - slot);
        } else {
          let direct = 0;
          for (let i = 0; i < bits - 4; i++) {
            range >>>= 1;
            const b = code >= range ? 1 : 0;
            if (b) code -= range;
            next();
            direct = direct * 2 + b;
          }
          far += direct * 16 + reverse(align, 4);
        }
      }
      rep.pop();
      rep.unshift(far);
      if (far === 0xffffffff) break;
    }
    if (rep[0]! >= at) throw new Error('다른 꼴');
    for (let i = length + 2; i > 0 && at < size; i--, at++) out[at] = out[at - rep[0]! - 1]!;
  }
  return out;
}

/** 목록에서 이름 칸(0x11)을 찾음. 앞의 칸들은 길이가 제각각이라, 파일 수와 이름 수가 맞는 자리를 고름 */
function namesIn(list: Uint8Array): string[] | null {
  for (let i = 1; i + 4 < list.length; i++) {
    if (list[i] !== 0x11) continue;
    try {
      const r = new Reader(list);
      r.at = i + 1;
      const size = r.num();
      const from = r.at + 1;
      const to = r.at + size;
      if (size < 5 || size % 2 !== 1 || to > list.length || list[r.at] !== 0 || list[to - 1] || list[to - 2]) continue;
      const names = new TextDecoder('utf-16le', { fatal: true }).decode(list.subarray(from, to)).slice(0, -1).split('\0');
      // eslint-disable-next-line no-control-regex
      if (names.every((n) => n && !/[\u0001-\u001f]/.test(n))) return names;
    } catch {
      // 우연히 같은 바이트. 다음 자리를 봄
    }
  }
  return null;
}

/** AES로 암호를 건 자료의 표시 */
const isLocked = (b: Uint8Array) => b.some((v, i) => v === 0x06 && b[i + 1] === 0xf1 && b[i + 2] === 0x07 && b[i + 3] === 0x01);

/** 읽지 못하면 null. 이름까지 암호를 걸었으면 이름 없는 하나 */
export async function sevenZipEntries(file: Blob): Promise<{ name: string; encrypted: boolean }[] | null> {
  const bytes = async (from: number, to: number) => new Uint8Array(await file.slice(from, to).arrayBuffer());
  const head = await bytes(0, 32);
  const view = new DataView(head.buffer);
  const start = 32 + Number(view.getBigUint64(12, true));
  const length = Number(view.getBigUint64(20, true));
  if (!length || length > MAX_LIST || start + length > file.size) return null;
  let list: Uint8Array = await bytes(start, start + length);
  // 눌린 목록을 풀면 다시 눌린 목록이 나올 수도 있음
  for (let depth = 0; depth < 4 && list[0] === 0x17; depth++) {
    if (isLocked(list)) return [{ name: '', encrypted: true }];
    const r = new Reader(list);
    r.expect(0x17, 0x06);
    const from = 32 + r.num();
    r.expect(1, 0x09);
    const packed = r.num();
    let v = r.byte();
    if (v === 0x0a) {
      // 눌린 자료의 확인값(CRC)
      r.expect(1);
      r.at += 4;
      v = r.byte();
    }
    if (v !== 0) return null;
    r.expect(0x07, 0x0b, 1, 0, 1, 0x23, 0x03, 0x01, 0x01, 0x05); // 묶음 하나, LZMA 하나.
    const props = list.subarray(r.at, r.at + 5);
    r.at += 5;
    r.expect(0x0c);
    const size = r.num();
    if (size > MAX_LIST || packed > MAX_LIST || from + packed > file.size) return null;
    list = unlzma(await bytes(from, from + packed), props, size);
  }
  if (list[0] !== 0x01) return null;
  const encrypted = isLocked(list);
  return namesIn(list)?.map((name) => ({ name, encrypted })) ?? null;
}

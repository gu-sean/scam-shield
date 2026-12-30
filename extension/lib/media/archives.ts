/** ISO·CAB·LZH 안의 파일 이름만 읽음. 내용은 풀지 않음 */
const MAX_NAMES = 2000;
const bytes = async (file: Blob, from: number, to: number) => new Uint8Array(await file.slice(from, to).arrayBuffer());
const view = (b: Uint8Array) => new DataView(b.buffer, b.byteOffset, b.byteLength);
const korean = (b: Uint8Array) => new TextDecoder('euc-kr').decode(b);

/** 디스크 이미지(.iso). 긴 이름과 한글이 든 목록(Joliet)이 있으면 그것을 봄 */
export async function isoNames(file: Blob): Promise<string[] | null> {
  const SECTOR = 2048;
  let root: [number, number] | null = null;
  let wide = false;
  for (let s = 16; s < 32; s++) {
    const b = await bytes(file, s * SECTOR, (s + 1) * SECTOR);
    if (b.length < SECTOR || String.fromCharCode(...b.subarray(1, 6)) !== 'CD001' || b[0] === 0xff) break;
    const joliet = b[0] === 2 && b[88] === 0x25 && b[89] === 0x2f;
    if (b[0] !== 1 && !joliet) continue;
    root = [view(b).getUint32(158, true), view(b).getUint32(166, true)];
    wide = joliet;
    if (joliet) break;
  }
  if (!root) return null;
  const names: string[] = [];
  const seen = new Set<number>();
  const folders = [root];
  for (let folder; (folder = folders.shift()) && names.length < MAX_NAMES && seen.size < 200; ) {
    if (seen.has(folder[0])) continue;
    seen.add(folder[0]);
    const b = await bytes(file, folder[0] * SECTOR, folder[0] * SECTOR + Math.min(folder[1], 1024 * 1024));
    for (let p = 0; p + 34 <= b.length; ) {
      const size = b[p]!;
      if (!size) {
        p = (Math.floor(p / SECTOR) + 1) * SECTOR; // 한 칸(2048)을 넘는 항목은 다음 칸에서 시작함
        continue;
      }
      const name = b.subarray(p + 33, p + 33 + b[p + 32]!);
      const v = view(b);
      // 이름이 0과 1인 것은 자기 자신과 윗 폴더
      if (!(name.length === 1 && name[0]! < 2) && p + 34 <= b.length) {
        if (b[p + 25]! & 2) folders.push([v.getUint32(p + 2, true), v.getUint32(p + 10, true)]);
        else names.push((wide ? new TextDecoder('utf-16be').decode(name) : korean(name)).replace(/;\d+$/, ''));
      }
      p += size;
    }
  }
  return names;
}

export async function cabNames(file: Blob): Promise<string[] | null> {
  const head = await bytes(file, 0, 36);
  const from = view(head).getUint32(16, true);
  const count = Math.min(view(head).getUint16(28, true), MAX_NAMES);
  const b = await bytes(file, from, from + count * 280);
  const names: string[] = [];
  for (let p = 0; names.length < count; ) {
    const end = b.indexOf(0, p + 16);
    if (end < 0) return null;
    const name = b.subarray(p + 16, end);
    names.push(b[p + 14]! & 0x80 ? new TextDecoder().decode(name) : korean(name));
    p = end + 1;
  }
  return names;
}

export async function lzhNames(file: Blob): Promise<string[] | null> {
  const names: string[] = [];
  for (let p = 0; p < file.size && names.length < MAX_NAMES; ) {
    const b = await bytes(file, p, p + 4096);
    if (!b[0] || b.length < 22) break;
    if (b[2] !== 0x2d || b[3] !== 0x6c || b[6] !== 0x2d) return null; // '-lh7-'
    const folder = b[5] === 0x64; // '-lhd-'
    const v = view(b);
    const level = b[20]!;
    let packed = v.getUint32(7, true);
    let name = level < 2 ? korean(b.subarray(22, 22 + b[21]!)) : '';
    let head = level === 2 ? v.getUint16(0, true) : b[0]! + 2;
    if (level > 2) return null;
    if (level > 0) {
      // 딸린 머리: 크기 2, 종류 1, 내용. 종류 1이 이름임
      let at = level === 2 ? 24 : head - 2;
      for (let size; at + 2 <= b.length && (size = v.getUint16(at, true)); at += size) {
        if (size < 3) return null;
        if (b[at + 2] === 1) name = korean(b.subarray(at + 3, at + size));
        if (level === 1) {
          head += size;
          packed -= size;
        }
      }
    }
    if (!folder) names.push(name);
    p += head + Math.max(0, packed);
  }
  return names.length ? names : null;
}

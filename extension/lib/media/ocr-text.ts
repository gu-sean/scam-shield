/** 사진에서 읽은 글을 검사하기 좋게 다듬음. 원래 없던 말을 지어내지 않고, 폭에서 꺾인 줄을 잇고 번호 꼴만 맞춤. */

// 숫자로 잘못 읽히기 쉬운 글자
const DIGIT: Record<string, string> = { O: '0', o: '0', I: '1', l: '1', '|': '1' };
const D = '[\\dOoIl|]';
// 휴대폰 번호 꼴. 가리기(lib/text/mask.ts)가 놓치지 않도록 010-1234-5678로 맞춤
const PHONE = new RegExp(`(?<![\\w.])([0Oo][1Il|]${D})\\s*[-.·]?\\s*(${D}{3,4})\\s*[-.·]?\\s*(${D}{4})(?![\\w])`, 'g');
const digits = (s: string) => s.replace(/[OoIl|]/g, (c) => DIGIT[c] ?? c);

const TAIL = /[A-Za-z0-9][A-Za-z0-9.\-_/:?=&%]*$/;
const HEAD = /^[A-Za-z0-9.\-_/?=&%]+/;
const DOMAIN = /^(https?:\/\/)?([a-z0-9-]+\.)+[a-z]{2,}([/?].*)?$/i;

// 화면에서 차지하는 폭: 한글은 영문·숫자의 두 배쯤
const width = (s: string) => [...s].reduce((n, c) => n + (c.charCodeAt(0) < 0x1100 ? 1 : 2), 0);

// 이보다 좁은 줄은 폭에서 꺾인 것이 아니라 짧게 쓴 말로 봄
const MIN_WRAP = 24;
// 말이 끝난 줄. 폭이 비슷한 짧은 말풍선이 이어지면 "벌어요"와 "같이 해요"가 붙음
const ENDED = /(니다|니까|[어아해세게네에예데까지이]요|하죠|[해보]줘|거야|할게|을게|줄게)$/;
// 말풍선 옆의 보낸 시각
const CLOCK = /^(오전|오후)\s*\d/;

export function tidyOcr(raw: string): string {
  const lines = raw
    .split('\n')
    .map((l) => l.replace(/[ \t]+/g, ' ').trim())
    .filter(Boolean);
  const widest = Math.max(0, ...lines.map(width));
  const out: string[] = [];
  let last = 0; // 바로 앞줄의 폭 (이어 붙이기 전)
  for (const line of lines) {
    const before = out[out.length - 1];
    const tail = before?.match(TAIL)?.[0];
    const head = line.match(HEAD)?.[0];
    // 말풍선 폭에서 꺾인 주소: 앞줄이 끝까지 찼고, 이으면 주소가 될 때만
    const address = tail && head && last >= widest * 0.7 && !DOMAIN.test(tail) && DOMAIN.test(tail + head);
    // 낱말 가운데서 꺾인 한글("오\n픈채팅"). 이어야 서버 규칙이 낱말을 알아봄
    const word =
      before && last >= Math.max(MIN_WRAP, widest * 0.85) && !CLOCK.test(line) && !ENDED.test(before) && /[가-힣]$/.test(before) && /^[가-힣]/.test(line);
    // 번호 가운데서 꺾이면 가리기가 알아보지 못해 그대로 나감. 꼭 이음
    const count = `${before?.match(/\d[\d\- ]*$/)?.[0] ?? ''}|${line.match(/^[\d-][\d\- ]*/)?.[0] ?? ''}`.split('|').map((n) => n.replace(/\D/g, '').length);
    const number = last >= widest * 0.7 && count[0]! > 0 && count[1]! > 0 && count[0]! + count[1]! >= 9;
    if (before && (address || word || number)) {
      out[out.length - 1] = before + line;
    } else {
      out.push(line);
    }
    last = width(line);
  }
  return out
    .join('\n')
    .replace(/[‐-―−]/g, '-')
    .replace(/(\d) ?- ?(?=\d)/g, '$1-')
    .replace(PHONE, (_m, a: string, b: string, c: string) => `${digits(a)}-${digits(b)}-${digits(c)}`);
}

/** 송금·입금 확인 화면 캡처로 보이는지. 진짜인지는 가리지 못하므로 확인 방법만 알림 */
export function looksLikeTransferProof(text: string): boolean {
  const t = text.replace(/\s+/g, '');
  const done = /(이체|송금|입금)(이|을|가)?(완료|확인증|되었습니다|했습니다|결과)|보냈습니다/.test(t);
  const fields = [/받는(분|사람)|예금주|수취인/, /보내는(분|사람)|출금계좌/, /[\d,]{4,}원/, /은행|뱅크|토스|계좌/];
  return done && fields.filter((f) => f.test(t)).length >= 2;
}

/** QR 내용이 웹 주소면 그 주소 (`#` 뒤는 보내지 않음) */
export function qrUrl(content: string): string | null {
  try {
    const url = new URL(content.trim());
    url.hash = '';
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return DOMAIN.test(content.trim()) ? `http://${content.trim()}` : null;
  }
}

/** 글자 인식이 잘 되는 크기로. 작은 PC 캡처는 키우고, 큰 사진은 줄임 */
export function ocrScale(width: number, height: number): number {
  const factor = width < 1000 ? Math.max(1, Math.round(1600 / width)) : Math.min(1, 2000 / width);
  const pixels = width * height * factor * factor;
  return pixels > MAX_PIXELS ? factor * Math.sqrt(MAX_PIXELS / pixels) : factor;
}
export const MAX_PIXELS = 24_000_000;

/** 밝기가 급하게 바뀌는 점(글자 테두리)이 가장 많은 창의 왼쪽 위 자리 */
export function densest(gray: ArrayLike<number>, width: number, height: number, w: number, h: number): [number, number] {
  const CELL = 50;
  const cols = Math.ceil(width / CELL);
  const rows = Math.ceil(height / CELL);
  const cells = new Float64Array(cols * rows);
  for (let y = 0; y + 3 < height; y += 3) {
    for (let x = 0; x + 3 < width; x += 3) {
      const at = y * width + x;
      if (Math.abs(gray[at]! - gray[at + 3]!) > 60 || Math.abs(gray[at]! - gray[at + 3 * width]!) > 60)
        cells[Math.floor(y / CELL) * cols + Math.floor(x / CELL)]!++;
    }
  }
  let best: [number, number] = [0, 0];
  let most = -1;
  for (let y = 0; y === 0 || y * CELL + h < height + CELL; y++) {
    for (let x = 0; x === 0 || x * CELL + w < width + CELL; x++) {
      let sum = 0;
      for (let r = y; r < Math.min(rows, y + Math.ceil(h / CELL)); r++)
        for (let c = x; c < Math.min(cols, x + Math.ceil(w / CELL)); c++) sum += cells[r * cols + c]!;
      if (sum > most) {
        most = sum;
        best = [Math.max(0, Math.min(x * CELL, width - w)), Math.max(0, Math.min(y * CELL, height - h))];
      }
    }
  }
  return best;
}

/** 50칸 창 하나에 든 글자 테두리의 수 가운데 가장 큰 값. 글자는 가로와 세로 테두리가 좁은 곳에 함께 몰려 있음 */
export function inkiness(gray: ArrayLike<number>, width: number, height: number): number {
  const CELL = 50;
  const cols = Math.ceil(width / CELL);
  const across = new Uint16Array(cols * Math.ceil(height / CELL));
  const down = new Uint16Array(across.length);
  for (let y = 0; y + 3 < height; y += 3) {
    for (let x = 0; x + 3 < width; x += 3) {
      const at = y * width + x;
      const cell = Math.floor(y / CELL) * cols + Math.floor(x / CELL);
      if (Math.abs(gray[at]! - gray[at + 3]!) > 20) across[cell]!++;
      if (Math.abs(gray[at]! - gray[at + 3 * width]!) > 20) down[cell]!++;
    }
  }
  let most = 0;
  for (let i = 0; i < across.length; i++) most = Math.max(most, 2 * Math.min(across[i]!, down[i]!));
  return most;
}

/** 이보다 적으면 글이 없는 사진 (네모 그림의 모서리가 30쯤) */
export const NO_INK = 40;

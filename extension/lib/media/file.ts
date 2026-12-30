/**
 * 파일 검사: 내용과 이름을 이 브라우저 안에서만 보고, 수상한 점의 코드와 SHA-256만 만듦
 * 파일을 실행하거나 풀어 저장하지 않음. 압축 파일은 목록만, 앱 설치 파일(APK)은 안의 설명서(AndroidManifest.xml)만 읽음
 * 코드 뜻과 점수는 서버가 정함 (backend/app/checks/files.py FILE_SIGNALS)
 */
import { cabNames, isoNames, lzhNames } from './archives';
import { sevenZipEntries } from './sevenzip';


export type FileKind = 'apk' | 'exe' | 'script' | 'archive' | 'office' | 'pdf' | 'image' | 'other';

export type FileSignal =
  | 'DISGUISED_NAME'
  | 'HIDDEN_NAME'
  | 'TYPE_MISMATCH'
  | 'APK_FILE'
  | 'APK_READS_SMS'
  | 'APK_ACCESSIBILITY'
  | 'APK_DEVICE_ADMIN'
  | 'APK_CALL_CONTROL'
  | 'APK_INSTALLS_APPS'
  | 'APK_OVERLAY'
  | 'APK_UNREADABLE'
  | 'SCRIPT_FILE'
  | 'EXE_FILE'
  | 'ARCHIVE_APK'
  | 'ARCHIVE_RUNNABLE'
  | 'ENCRYPTED_ARCHIVE'
  | 'ARCHIVE_UNSEEN'
  | 'OFFICE_MACRO'
  | 'OFFICE_REMOTE'
  | 'PDF_ACTION'
  | 'HTML_LOGIN'
  | 'HTML_HIDDEN';

export interface FileFacts {
  /** 너무 커서 해시를 만들지 못했으면 null */
  sha256: string | null;
  kind: FileKind;
  signals: FileSignal[];
}

/** 이보다 크면 해시를 만들지 않음 (통째로 메모리에 올려야 함) */
export const MAX_HASH_BYTES = 300 * 1024 * 1024;
const MAX_MANIFEST = 8 * 1024 * 1024;
const MAX_DIRECTORY = 32 * 1024 * 1024;
const MAX_ENTRIES = 50_000;

const words = (s: string) => new Set(s.split(' '));
const APP_EXT = words('apk apks apkm xapk aab');
const EXE_EXT = words('exe msi msix appx com pif scr cpl dll dmg pkg');
const SCRIPT_EXT = words('bat cmd ps1 vbs vbe js jse wsf wsh hta lnk jar reg msc url scf chm');
const DOC_EXT = words(
  'pdf doc docx docm xls xlsx xlsm ppt pptx pptm hwp hwpx txt rtf csv odt ods jpg jpeg png gif bmp webp heic svg mp3 m4a wav mp4 mov avi mkv',
);
const IMAGE_EXT = words('jpg jpeg png gif bmp webp heic');
const MAX_TAR = 64 * 1024 * 1024;
const ARCHIVE_EXT = words('zip rar 7z alz egg tar gz tgz iso img cab lzh lha');
const OFFICE_EXT = words('doc docx docm xls xlsx xlsm ppt pptx pptm hwp hwpx rtf odt ods');
const WEB_EXT = words('html htm shtml xhtml mht mhtml svg');
const isRunnable = (ext: string) => APP_EXT.has(ext) || EXE_EXT.has(ext) || SCRIPT_EXT.has(ext);

/** "사진.jpg (1).APK " → ['jpg', 'apk']. 뒤에서 두 확장자만 봄 */
function extensions(name: string): [string, string] {
  const base = (name.split(/[\\/]/).pop() ?? '')
    .replace(/[\u200b-\u200f\u202a-\u202e\u2066-\u2069]/g, '')
    .replace(/\s*\(\d+\)/g, '')
    .replace(/[\s.]+$/, '')
    .toLowerCase();
  const parts = base.split('.').map((p) => p.trim());
  return [(parts.length > 2 && parts.at(-2)) || '', (parts.length > 1 && parts.at(-1)) || ''];
}

/** 문서·사진 이름으로 꾸민 실행 파일: "청첩장.pdf.apk", "사진.jpg            .exe" */
export function disguisedName(name: string): boolean {
  const [before, last] = extensions(name);
  return isRunnable(last) && (DOC_EXT.has(before) || /\s{4,}\.\w+\s*$/.test(name));
}

/** 글자 방향을 뒤집는 문자: "사진gpj.exe"를 "사진exe.jpg"처럼 보이게 함 */
export const hiddenName = (name: string) => /[\u202a-\u202e\u2066-\u2069]/.test(name);

const startsWith = (b: Uint8Array, ...sig: number[]) => sig.every((v, i) => b[i] === v);

function kindByMagic(b: Uint8Array): FileKind | 'zip' | 'ole' | null {
  if (startsWith(b, 0x50, 0x4b, 0x03, 0x04) || startsWith(b, 0x50, 0x4b, 0x05, 0x06)) return 'zip';
  if (startsWith(b, 0x4d, 0x5a) || startsWith(b, 0x7f, 0x45, 0x4c, 0x46)) return 'exe';
  if (startsWith(b, 0xd0, 0xcf, 0x11, 0xe0)) return 'ole';
  if (startsWith(b, 0x25, 0x50, 0x44, 0x46)) return 'pdf';
  if (startsWith(b, 0x4c, 0x00, 0x00, 0x00, 0x01, 0x14, 0x02)) return 'script'; // 바로 가기(.lnk)
  if (startsWith(b, 0x52, 0x61, 0x72, 0x21) || startsWith(b, 0x37, 0x7a, 0xbc, 0xaf)) return 'archive';
  if (startsWith(b, 0x41, 0x4c, 0x5a, 0x01) || startsWith(b, 0x45, 0x47, 0x47, 0x41)) return 'archive'; // 알집(alz, egg)
  if (startsWith(b, 0x4d, 0x53, 0x43, 0x46) || (b[2] === 0x2d && b[3] === 0x6c && b[4] === 0x68 && b[6] === 0x2d)) return 'archive'; // cab, lzh
  if (startsWith(b, 0xff, 0xd8, 0xff) || startsWith(b, 0x89, 0x50, 0x4e, 0x47) || startsWith(b, 0x47, 0x49, 0x46, 0x38))
    return 'image';
  return null;
}

function kindByExtension(ext: string): FileKind {
  if (APP_EXT.has(ext)) return 'apk';
  if (EXE_EXT.has(ext)) return 'exe';
  if (SCRIPT_EXT.has(ext)) return 'script';
  if (ARCHIVE_EXT.has(ext)) return 'archive';
  if (OFFICE_EXT.has(ext)) return 'office';
  if (ext === 'pdf') return 'pdf';
  return IMAGE_EXT.has(ext) ? 'image' : 'other';
}

// --- ZIP -------------------------------------------------------------------------------------

interface ZipEntry {
  name: string;
  encrypted: boolean;
  method: number;
  size: number;
  offset: number;
}

const bytesOf = async (file: Blob, start: number, end: number) =>
  new Uint8Array(await file.slice(Math.max(0, start), Math.max(0, end)).arrayBuffer());
const viewOf = (b: Uint8Array) => new DataView(b.buffer, b.byteOffset, b.byteLength);

/** 파일 끝의 목록만 읽음. 읽을 수 없으면 null */
async function zipEntries(file: Blob): Promise<ZipEntry[] | null> {
  const tail = await bytesOf(file, file.size - 65_557, file.size);
  const tv = viewOf(tail);
  let end = tail.length - 22;
  while (end >= 0 && tv.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) return null;
  const size = tv.getUint32(end + 12, true);
  const start = tv.getUint32(end + 16, true);
  if (size > MAX_DIRECTORY || start + size > file.size) return null;
  const dir = await bytesOf(file, start, start + size);
  const v = viewOf(dir);
  const entries: ZipEntry[] = [];
  const decoder = new TextDecoder();
  for (let p = 0; p + 46 <= dir.length && entries.length < MAX_ENTRIES; ) {
    if (v.getUint32(p, true) !== 0x02014b50) break;
    const nameLength = v.getUint16(p + 28, true);
    entries.push({
      name: decoder.decode(dir.subarray(p + 46, p + 46 + nameLength)),
      encrypted: (v.getUint16(p + 8, true) & 1) === 1,
      method: v.getUint16(p + 10, true),
      size: v.getUint32(p + 20, true),
      offset: v.getUint32(p + 42, true),
    });
    p += 46 + nameLength + v.getUint16(p + 30, true) + v.getUint16(p + 32, true);
  }
  return entries;
}

/** 압축을 메모리에서만 풂. limit를 넘으면 그만둠 (작은 파일이 끝없이 커지는 공격 막기) */
async function readEntry(file: Blob, entry: ZipEntry, limit: number): Promise<Uint8Array | null> {
  if (entry.size > limit) return null;
  const head = viewOf(await bytesOf(file, entry.offset, entry.offset + 30));
  if (head.byteLength < 30) return null;
  const start = entry.offset + 30 + head.getUint16(26, true) + head.getUint16(28, true);
  const body = file.slice(start, start + entry.size);
  // 안드로이드는 모르는 압축 방식을 '압축 안 함'으로 읽음. 악성 앱이 이 점으로 검사 도구를 속임
  if (entry.method !== 8) return new Uint8Array(await body.arrayBuffer());
  const reader = body.stream().pipeThrough(new DecompressionStream('deflate-raw')).getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.length;
    if (total > limit) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const out = new Uint8Array(total);
  let at = 0;
  for (const c of chunks) {
    out.set(c, at);
    at += c.length;
  }
  return out;
}

// --- RAR·ALZ 목록 --------------------------------------------------------------------------------

type Listed = Pick<ZipEntry, 'name' | 'encrypted'>;
const HEADER = 8 * 1024;
const MAX_LISTED = 2_000;

/** 파일 이름만 읽음. 목록까지 암호로 가렸으면 이름이 빈 암호 항목 하나, 읽을 수 없으면 null */
async function rarEntries(file: Blob): Promise<Listed[] | null> {
  const five = (await bytesOf(file, 6, 8))[0] === 1;
  const out: Listed[] = [];
  for (let p = five ? 8 : 7; p < file.size && out.length < MAX_LISTED; ) {
    const b = await bytesOf(file, p, p + HEADER);
    const v = viewOf(b);
    if (!five) {
      if (b.length < 7) break;
      const type = b[2]!;
      const flags = v.getUint16(3, true);
      const size = v.getUint16(5, true);
      if (size < 7 || type < 0x72 || type > 0x7b) return out.length ? out : null;
      if (type === 0x73 && flags & 0x80) return [{ name: '', encrypted: true }];
      if (type === 0x7b) break;
      if (type === 0x74) {
        const at = 32 + (flags & 0x100 ? 8 : 0);
        const raw = b.subarray(at, at + v.getUint16(26, true));
        const end = raw.indexOf(0); // 옛 이름 뒤에 유니코드 이름이 붙어 있을 때
        out.push({ name: new TextDecoder().decode(end < 0 ? raw : raw.subarray(0, end)), encrypted: (flags & 4) !== 0 });
      }
      p += size + (flags & 0x8000 || type === 0x74 ? v.getUint32(7, true) : 0);
      continue;
    }
    let at = 4;
    const vint = () => {
      let n = 0;
      for (let shift = 1; ; shift *= 128) {
        const x = v.getUint8(at++);
        n += (x & 127) * shift;
        if (!(x & 128)) return n;
      }
    };
    const size = vint();
    const start = at;
    if (size < 2) return out.length ? out : null;
    const type = vint();
    const flags = vint();
    const extra = flags & 1 ? vint() : 0;
    const data = flags & 2 ? vint() : 0;
    if (type === 4) return [{ name: '', encrypted: true }];
    if (type === 5) break;
    if (type === 2) {
      const f = vint();
      vint();
      vint();
      at += (f & 2 ? 4 : 0) + (f & 4 ? 4 : 0);
      vint();
      vint();
      const length = vint();
      const name = new TextDecoder().decode(b.subarray(at, at + length));
      let encrypted = false;
      for (at = start + size - extra; extra && at < start + size; ) {
        const record = vint();
        const next = at + record;
        if (vint() === 1) encrypted = true;
        if (record < 1) break;
        at = next;
      }
      if (!(f & 1)) out.push({ name, encrypted });
    }
    p += start + size + data;
  }
  return out;
}

async function alzEntries(file: Blob): Promise<Listed[] | null> {
  const out: Listed[] = [];
  for (let p = 8; p < file.size && out.length < MAX_LISTED; ) {
    const b = await bytesOf(file, p, p + HEADER);
    const v = viewOf(b);
    if (!startsWith(b, 0x42, 0x4c, 0x5a, 0x01)) break; // 'BLZ': 파일 하나
    const encrypted = (b[11]! & 1) !== 0;
    const width = b[11]! >> 4;
    let at = 13;
    let size = 0;
    if (width) {
      for (let i = 0; i < width; i++) size += v.getUint8(at + 6 + i) * 256 ** i;
      at += 6 + width * 2;
    }
    const name = new TextDecoder('euc-kr').decode(b.subarray(at, at + v.getUint16(4, true)));
    out.push({ name, encrypted });
    p += at + v.getUint16(4, true) + (encrypted ? 12 : 0) + size;
  }
  return out.length ? out : null;
}

/** TAR(.tar, .tar.gz): 파일마다 512바이트 머리에 이름이 그대로 있음. 앞의 64MB까지만 봄 */
async function tarEntries(file: Blob): Promise<Listed[] | null> {
  let b = await bytesOf(file, 0, MAX_TAR);
  if (startsWith(b, 0x1f, 0x8b)) {
    const reader = file.stream().pipeThrough(new DecompressionStream('gzip')).getReader();
    const parts: Uint8Array[] = [];
    let got = 0;
    for (let step; got < MAX_TAR && !(step = await reader.read()).done; got += step.value.length) parts.push(step.value);
    void reader.cancel().catch(() => {});
    b = new Uint8Array(got);
    parts.reduce((at, part) => (b.set(part, at), at + part.length), 0);
  }
  if (String.fromCharCode(...b.subarray(257, 262)) !== 'ustar') return null;
  const out: Listed[] & { cut?: boolean } = [];
  const text = (from: number, length: number) => new TextDecoder().decode(b.subarray(from, from + length)).split('\0')[0]!;
  let long = '';
  let p = 0;
  while (p + 512 <= b.length && b[p] && out.length < MAX_LISTED) {
    const size = parseInt(text(p + 124, 12).trim() || '0', 8);
    if (!(size >= 0)) break;
    const type = String.fromCharCode(b[p + 156]!);
    // 긴 이름과 한글 이름은 앞의 다른 칸에 따로 적음 (L: GNU, x: pax)
    if (type === 'L') long = text(p + 512, size);
    else if (type === 'x') long = /\d+ path=([^\n]*)\n/.exec(text(p + 512, size))?.[1] ?? long;
    else {
      if (type !== '5') out.push({ name: long || text(p, 100), encrypted: false });
      long = '';
    }
    p += 512 + Math.ceil(size / 512) * 512;
  }
  out.cut = b.length >= MAX_TAR && p + 512 > b.length;
  return out;
}

const named = (read: (file: Blob) => Promise<string[] | null>) => async (file: Blob) =>
  (await read(file))?.map((name): Listed => ({ name, encrypted: false })) ?? null;
/** 둘 다 첫 바이트로는 알 수 없음 */
const isoOrTar = async (file: Blob) => (await named(isoNames)(file)) ?? tarEntries(file);

function archiveSignals(files: Listed[] & { cut?: boolean }, most = MAX_LISTED): FileSignal[] {
  const out: FileSignal[] = [];
  const inner = files.filter((e) => isRunnable(extensions(e.name)[1]));
  if (inner.some((e) => APP_EXT.has(extensions(e.name)[1]))) out.push('ARCHIVE_APK');
  // 소스 코드 묶음에는 .js·.bat가 흔함: 스크립트는 파일이 몇 개뿐인 묶음에서만 셈
  const few = files.length <= 5;
  if (inner.some((e) => EXE_EXT.has(extensions(e.name)[1]) || (few && SCRIPT_EXT.has(extensions(e.name)[1])))) out.push('ARCHIVE_RUNNABLE');
  if (inner.some((e) => disguisedName(e.name))) out.push('DISGUISED_NAME');
  if (inner.some((e) => e.encrypted) || files.some((e) => e.encrypted && !e.name)) out.push('ENCRYPTED_ARCHIVE');
  // 앞부분만 보고 '의심할 점 없음'이라 하지 않음. 다른 신호가 있으면 그것을 알리는 것으로 넉넉함
  if (!out.length && (files.cut || files.length >= most)) out.push('ARCHIVE_UNSEEN');
  return out;
}

// --- 웹 문서·PDF ---------------------------------------------------------------------------------

const MAX_TEXT_SCAN = 4 * 1024 * 1024;

/** 파일로 받은 웹 문서: 로그인 화면이거나 내용을 숨겨 두었는지 */
export function webSignals(html: string): FileSignal[] {
  const out: FileSignal[] = [];
  if (/<input[^>]{0,500}type\s*=\s*["']?password/i.test(html)) out.push('HTML_LOGIN');
  // 내용을 부호로 바꿔 두고 열 때 풀어 쓰는 문서. 도서관(라이브러리) 코드의 atob와 가르려고 긴 부호 덩어리를 함께 봄
  if (/\b(atob|unescape|fromCharCode|decodeURIComponent)\s*\(/.test(html) && /(document\s*\.\s*write|\beval\s*\(|\.innerHTML|location\s*(\.href)?\s*=)/.test(html) && /[A-Za-z0-9+/=%\\,]{400,}/.test(html))
    out.push('HTML_HIDDEN');
  return out;
}

/** 열 때 프로그램이나 스크립트를 실행하는 PDF. 압축된 부분은 보지 못함 */
export const pdfSignals = (pdf: string): FileSignal[] => (/\/(Launch|JavaScript|JS)\b/.test(pdf) ? ['PDF_ACTION'] : []);

const textOf = async (file: Blob) => new TextDecoder('utf-8').decode(await bytesOf(file, 0, MAX_TEXT_SCAN));

/** 문서를 열 때 인터넷의 다른 문서(서식)를 불러오는지. 매크로가 없는 것처럼 보이게 하는 수법 */
async function loadsRemote(file: Blob, entries: ZipEntry[]): Promise<boolean> {
  for (const e of entries.filter((x) => /_rels\/(settings|document|workbook|presentation)\.xml\.rels$/.test(x.name)).slice(0, 5)) {
    const data = await readEntry(file, e, MAX_TEXT_SCAN).catch(() => null);
    for (const [tag] of data ? new TextDecoder().decode(data).matchAll(/<Relationship\b[^>]*>/g) : []) {
      if (/TargetMode="External"/i.test(tag) && /\/(attachedTemplate|oleObject|frame|subDocument)"/i.test(tag)) return true;
    }
  }
  return false;
}

// --- AndroidManifest.xml (이진 XML) --------------------------------------------------------------

export interface ManifestFacts {
  /** 앱이 달라고 하는 권한 */
  uses: Set<string>;
  /** 서비스·수신기에 붙은 권한 (접근성 서비스, 기기 관리자를 여기서 앎) */
  guards: Set<string>;
}

const ATTR_NAME = 0x01010003;
const ATTR_PERMISSION = 0x01010006;

/** 권한만 읽음. 읽을 수 없으면 null */
export function readManifest(b: Uint8Array): ManifestFacts | null {
  try {
    const v = viewOf(b);
    const strings: string[] = [];
    let attrIds: number[] = [];
    const facts: ManifestFacts = { uses: new Set(), guards: new Set() };
    let elements = 0;
    for (let p = v.getUint16(2, true); p + 8 <= b.length; ) {
      const type = v.getUint16(p, true);
      const headerSize = v.getUint16(p + 2, true);
      const size = v.getUint32(p + 4, true);
      if (size < 8) return null;
      if (type === 0x0001 && strings.length === 0) {
        readStrings(b, v, p, headerSize, strings);
      } else if (type === 0x0180) {
        const count = Math.min((size - headerSize) >> 2, 10_000);
        attrIds = Array.from({ length: count }, (_, i) => v.getUint32(p + headerSize + i * 4, true));
      } else if (type === 0x0102) {
        elements++;
        const tag = strings[v.getUint32(p + headerSize + 4, true)];
        const first = p + headerSize + v.getUint16(p + headerSize + 8, true);
        const step = v.getUint16(p + headerSize + 10, true) || 20;
        const count = v.getUint16(p + headerSize + 12, true);
        for (let i = 0; i < count; i++) {
          const a = first + i * step;
          const nameIndex = v.getUint32(a + 4, true);
          // 이름 글자는 지우거나 바꿔 둘 수 있지만 번호(리소스 ID)는 안드로이드가 쓰므로 못 바꿈
          const id = attrIds[nameIndex];
          const isName = id === ATTR_NAME || (id === undefined && strings[nameIndex] === 'name');
          const isGuard = id === ATTR_PERMISSION || (id === undefined && strings[nameIndex] === 'permission');
          if (!isName && !isGuard) continue;
          const raw = v.getUint32(a + 8, true);
          const value = strings[raw] ?? (v.getUint8(a + 15) === 3 ? strings[v.getUint32(a + 16, true)] : undefined);
          if (!value) continue;
          if (isName && tag?.startsWith('uses-permission')) facts.uses.add(value);
          if (isGuard && (tag === 'service' || tag === 'receiver')) facts.guards.add(value);
        }
      }
      p += size;
    }
    return elements > 0 && strings.length > 0 ? facts : null;
  } catch {
    return null; // 범위를 벗어난 값: 깨졌거나 일부러 망가뜨린 파일
  }
}

function readStrings(b: Uint8Array, v: DataView, p: number, headerSize: number, out: string[]): void {
  const count = Math.min(v.getUint32(p + 8, true), 200_000);
  const utf8 = (v.getUint32(p + 16, true) & 0x100) !== 0;
  const base = p + v.getUint32(p + 20, true);
  const decoder = new TextDecoder(utf8 ? 'utf-8' : 'utf-16le');
  for (let i = 0; i < count; i++) {
    let s = base + v.getUint32(p + headerSize + i * 4, true);
    let length: number;
    if (utf8) {
      s += v.getUint8(s) & 0x80 ? 2 : 1; // 글자 수는 건너뛰고 바이트 수를 읽음
      length = v.getUint8(s++);
      if (length & 0x80) length = ((length & 0x7f) << 8) | v.getUint8(s++);
    } else {
      length = v.getUint16(s, true);
      s += 2;
      if (length & 0x8000) {
        length = ((length & 0x7fff) << 16) | v.getUint16(s, true);
        s += 2;
      }
      length *= 2;
    }
    out.push(decoder.decode(b.subarray(s, s + length)));
  }
}

const P = 'android.permission.';
const SMS = ['READ_SMS', 'RECEIVE_SMS', 'SEND_SMS', 'RECEIVE_MMS'];
const CALLS = ['PROCESS_OUTGOING_CALLS', 'WRITE_CALL_LOG', 'ANSWER_PHONE_CALLS'];

export function manifestSignals(m: ManifestFacts): FileSignal[] {
  const uses = (names: string[]) => names.some((n) => m.uses.has(P + n));
  const out: FileSignal[] = [];
  if (uses(SMS)) out.push('APK_READS_SMS');
  if (m.guards.has(`${P}BIND_ACCESSIBILITY_SERVICE`)) out.push('APK_ACCESSIBILITY');
  if (m.guards.has(`${P}BIND_DEVICE_ADMIN`)) out.push('APK_DEVICE_ADMIN');
  if (uses(CALLS)) out.push('APK_CALL_CONTROL');
  if (uses(['REQUEST_INSTALL_PACKAGES'])) out.push('APK_INSTALLS_APPS');
  if (uses(['SYSTEM_ALERT_WINDOW'])) out.push('APK_OVERLAY');
  return out;
}

// --- 모으기 ------------------------------------------------------------------------------------

async function sha256Of(file: Blob): Promise<string | null> {
  if (file.size > MAX_HASH_BYTES) return null;
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  return [...new Uint8Array(digest)].map((x) => x.toString(16).padStart(2, '0')).join('');
}

async function apkSignals(file: Blob, manifest: ZipEntry | undefined): Promise<FileSignal[]> {
  const data = manifest && (await readEntry(file, manifest, MAX_MANIFEST).catch(() => null));
  const facts = data && readManifest(data);
  return facts ? manifestSignals(facts) : ['APK_UNREADABLE'];
}

export async function inspectFile(file: Blob, name: string): Promise<FileFacts> {
  const [, ext] = extensions(name);
  const signals = new Set<FileSignal>();
  const magic = kindByMagic(await bytesOf(file, 0, 16));
  let kind: FileKind = magic === null || magic === 'zip' || magic === 'ole' ? kindByExtension(ext) : magic;

  if (magic === 'zip') {
    const entries = await zipEntries(file).catch(() => null);
    const manifest = entries?.find((e) => e.name === 'AndroidManifest.xml');
    const files = entries?.filter((e) => !e.name.endsWith('/')) ?? [];
    if (manifest || (ext === 'apk' && !files.some((e) => e.name.endsWith('.apk')))) {
      kind = 'apk';
      for (const s of await apkSignals(file, manifest)) signals.add(s);
    } else if (files.some((e) => e.name === '[Content_Types].xml') || OFFICE_EXT.has(ext)) {
      kind = 'office';
      if (files.some((e) => /(^|\/)vbaProject\.bin$/i.test(e.name))) signals.add('OFFICE_MACRO');
      if (entries && (await loadsRemote(file, entries))) signals.add('OFFICE_REMOTE');
    } else if (ext !== 'jar') {
      kind = 'archive';
      for (const s of entries ? archiveSignals(files, MAX_ENTRIES) : (['ARCHIVE_UNSEEN'] as const)) signals.add(s);
    }
  } else if (magic === 'ole') {
    kind = ext === 'msi' ? 'exe' : 'office';
  } else if (magic === null && ext === 'apk') {
    signals.add('APK_UNREADABLE');
  } else if (kind === 'archive') {
    const head = await bytesOf(file, 0, 4);
    const read = head[0] === 0x52 ? rarEntries : head[0] === 0x41 ? alzEntries : head[0] === 0x37 ? sevenZipEntries : head[0] === 0x4d ? named(cabNames) : head[2] === 0x2d ? named(lzhNames) : isoOrTar;
    const listed = await read(file).catch(() => null);
    for (const s of listed ? archiveSignals(listed, read === sevenZipEntries ? Infinity : MAX_LISTED) : (['ARCHIVE_UNSEEN'] as const)) signals.add(s);
  } else if (kind === 'pdf') {
    for (const s of pdfSignals(await textOf(file))) signals.add(s);
  } else if (magic === null && WEB_EXT.has(ext)) {
    for (const s of webSignals(await textOf(file))) signals.add(s);
  }

  if (kind === 'apk') signals.add('APK_FILE');
  if (kind === 'script') signals.add('SCRIPT_FILE');
  if (kind === 'exe') signals.add('EXE_FILE');
  if ((kind === 'apk' || kind === 'exe' || kind === 'script') && DOC_EXT.has(ext)) signals.add('TYPE_MISMATCH');
  if (disguisedName(name)) signals.add('DISGUISED_NAME');
  if (hiddenName(name)) signals.add('HIDDEN_NAME');
  return { sha256: await sha256Of(file), kind, signals: [...signals] };
}

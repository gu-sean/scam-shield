import { describe, expect, it } from 'vitest';
import { deflateRawSync } from 'node:zlib';
import { disguisedName, hiddenName, inspectFile, readManifest } from './file';

const u16 = (n: number) => [n & 255, (n >> 8) & 255];
const u32 = (n: number) => [...u16(n & 0xffff), ...u16(n >>> 16)];
const ascii = (s: string) => [...new TextEncoder().encode(s)];

interface Entry {
  name: string;
  data?: Uint8Array;
  deflate?: boolean;
  method?: number;
  encrypted?: boolean;
}

function zip(entries: Entry[]): Uint8Array {
  const body: number[] = [];
  const dir: number[] = [];
  for (const e of entries) {
    const raw = e.data ?? new Uint8Array([1]);
    const data = e.deflate ? new Uint8Array(deflateRawSync(raw)) : raw;
    const name = ascii(e.name);
    const common = [
      ...u16(20), ...u16(e.encrypted ? 1 : 0), ...u16(e.method ?? (e.deflate ? 8 : 0)), ...u32(0), ...u32(0),
      ...u32(data.length), ...u32(raw.length), ...u16(name.length), ...u16(0),
    ];
    dir.push(...u32(0x02014b50), ...u16(20), ...common, ...u16(0), ...u16(0), ...u16(0), ...u32(0), ...u32(body.length), ...name);
    body.push(...u32(0x04034b50), ...common, ...name, ...data);
  }
  const end = [...u32(0x06054b50), ...u32(0), ...u16(entries.length), ...u16(entries.length), ...u32(dir.length), ...u32(body.length), ...u16(0)];
  return new Uint8Array([...body, ...dir, ...end]);
}

/** 이진 XML 만들기. attrs는 [속성 이름 번호(0 name, 1 permission), 값] */
function manifest(tags: [string, [number, string][]][], { utf8 = false, attrNames = ['name', 'permission'] } = {}): Uint8Array {
  const strings = [...attrNames, ...tags.flatMap(([t, a]) => [t, ...a.map(([, v]) => v)])];
  const idx = (s: string) => strings.indexOf(s, 2);
  const offsets: number[] = [];
  const pool: number[] = [];
  for (const s of strings) {
    offsets.push(pool.length);
    if (utf8) pool.push(s.length, s.length, ...ascii(s), 0);
    else pool.push(...u16(s.length), ...[...s].flatMap((c) => u16(c.charCodeAt(0))), 0, 0);
  }
  while (pool.length % 4) pool.push(0);
  const start = 28 + offsets.length * 4;
  const chunk = (type: number, header: number[], rest: number[]) => [
    ...u16(type), ...u16(8 + header.length), ...u32(8 + header.length + rest.length), ...header, ...rest,
  ];
  const parts = [
    ...chunk(1, [...u32(strings.length), ...u32(0), ...u32(utf8 ? 0x100 : 0), ...u32(start), ...u32(0)], [...offsets.flatMap(u32), ...pool]),
    ...chunk(0x180, [], [...u32(0x01010003), ...u32(0x01010006)]),
    ...tags.flatMap(([tag, attrs]) =>
      chunk(0x102, [...u32(1), ...u32(0xffffffff)], [
        ...u32(0xffffffff), ...u32(idx(tag)), ...u16(20), ...u16(20), ...u16(attrs.length), ...u16(0), ...u16(0), ...u16(0),
        ...attrs.flatMap(([n, v]) => [...u32(0), ...u32(n), ...u32(idx(v)), ...u16(8), 0, 3, ...u32(idx(v))]),
      ]),
    ),
  ];
  return new Uint8Array([...u16(3), ...u16(8), ...u32(8 + parts.length), ...parts]);
}

const SPY: [string, [number, string][]][] = [
  ['uses-permission', [[0, 'android.permission.READ_SMS']]],
  ['uses-permission', [[0, 'android.permission.REQUEST_INSTALL_PACKAGES']]],
  ['service', [[0, '.Watch'], [1, 'android.permission.BIND_ACCESSIBILITY_SERVICE']]],
  ['receiver', [[0, '.Admin'], [1, 'android.permission.BIND_DEVICE_ADMIN']]],
];
const HARMLESS: [string, [number, string][]][] = [
  ['uses-permission', [[0, 'android.permission.INTERNET']]],
  ['activity', [[0, 'android.permission.READ_SMS']]],
];
const inspect = (data: Uint8Array | string, name: string) => inspectFile(new Blob([data as BlobPart]), name);
const sorted = async (data: Uint8Array | string, name: string) => (await inspect(data, name)).signals.sort();

describe('파일 이름', () => {
  it.each(['청첩장.pdf.apk', '사진.jpg (1).exe', '택배 조회.JPG.APK ', '사진.jpg              .scr', '사진            .exe'])('꾸민 이름 %s', (n) =>
    expect(disguisedName(n)).toBe(true));
  it.each(['app-release.apk', 'jquery.min.js', 'setup.v1.2.exe', '보고서.pdf', '2024.12.22 회의.docx', 'archive.tar.gz'])('보통 이름 %s', (n) =>
    expect(disguisedName(n)).toBe(false));
  it('방향 뒤집기 문자', () => {
    expect(hiddenName('사진\u202egpj.exe')).toBe(true);
    expect(hiddenName('사진.jpg')).toBe(false);
  });
});

describe('앱 설치 파일', () => {
  it.each([{ utf8: false }, { utf8: true }])('권한을 읽는다 %o', async (opt) => {
    const apk = zip([{ name: 'classes.dex' }, { name: 'AndroidManifest.xml', data: manifest(SPY, opt), deflate: true }]);
    expect(await inspect(apk, 'delivery.apk')).toMatchObject({ kind: 'apk', sha256: expect.stringMatching(/^[0-9a-f]{64}$/) });
    expect(await sorted(apk, 'delivery.apk')).toEqual(
      ['APK_ACCESSIBILITY', 'APK_DEVICE_ADMIN', 'APK_FILE', 'APK_INSTALLS_APPS', 'APK_READS_SMS']);
  });
  it('위험한 권한이 없으면 설치 파일이라는 것만', async () => {
    const apk = zip([{ name: 'AndroidManifest.xml', data: manifest(HARMLESS), deflate: true }]);
    expect(await sorted(apk, 'app.apk')).toEqual(['APK_FILE']);
  });
  it('이름을 사진으로 바꿔도 내용으로 안다', async () => {
    const apk = zip([{ name: 'AndroidManifest.xml', data: manifest(HARMLESS), deflate: true }]);
    expect(await sorted(apk, '돌잔치.jpg')).toEqual(['APK_FILE', 'TYPE_MISMATCH']);
  });
  it('검사 도구를 속이는 꾸밈을 넘는다: 엉뚱한 압축 방식·암호 표시·지운 속성 이름', async () => {
    const data = manifest(SPY, { attrNames: ['', ''] });
    const apk = zip([{ name: 'AndroidManifest.xml', data, method: 9999, encrypted: true }]);
    expect(await sorted(apk, 'x.apk')).toContain('APK_READS_SMS');
  });
  it('읽지 못하면 그렇다고 알린다', async () => {
    const broken = zip([{ name: 'AndroidManifest.xml', data: new Uint8Array([3, 0, 8, 0, 9, 9, 9]) }]);
    expect(await sorted(broken, 'x.apk')).toEqual(['APK_FILE', 'APK_UNREADABLE']);
    expect(await sorted('그냥 글', 'x.apk')).toEqual(['APK_FILE', 'APK_UNREADABLE']);
    expect(await sorted(zip([{ name: 'a.txt' }]).slice(0, 40), 'x.apk')).toEqual(['APK_FILE', 'APK_UNREADABLE']);
  });
  it('크게 부풀어 오르는 설명서는 풀다 만다', async () => {
    const bomb = zip([{ name: 'AndroidManifest.xml', data: new Uint8Array(20 * 1024 * 1024), deflate: true }]);
    expect(await sorted(bomb, 'x.apk')).toEqual(['APK_FILE', 'APK_UNREADABLE']);
  });
  it('어디서 잘려도 예외 없이 끝난다', () => {
    const m = manifest(SPY);
    for (let n = 0; n < m.length; n += 7) expect(() => readManifest(m.slice(0, n))).not.toThrow();
  });
});

describe('다른 파일', () => {
  const exe = new Uint8Array([0x4d, 0x5a, 0, 0]);
  it.each<[string, Uint8Array | string, string, string[]]>([
    ['보고서.pdf', '%PDF-1.7', 'pdf', []],
    ['사진.jpg', new Uint8Array([0xff, 0xd8, 0xff, 0xe0]), 'image', []],
    ['메모.txt', 'MIT 라이선스', 'other', []],
    ['빈 파일', '', 'other', []],
    ['setup.exe', exe, 'exe', ['EXE_FILE']],
    ['견적서.pdf', exe, 'exe', ['EXE_FILE', 'TYPE_MISMATCH']],
    ['영수증.pdf.vbs', 'x', 'script', ['DISGUISED_NAME', 'SCRIPT_FILE']],
    ['공문.hwp', new Uint8Array([0xd0, 0xcf, 0x11, 0xe0]), 'office', []],
    ['보고서.docx', zip([{ name: '[Content_Types].xml' }]), 'office', []],
    ['급여.xlsm', zip([{ name: '[Content_Types].xml' }, { name: 'xl/vbaProject.bin' }]), 'office', ['OFFICE_MACRO']],
    ['사진.zip', zip([{ name: 'a/1.jpg' }]), 'archive', []],
    ['택배.zip', zip([{ name: 'app.apk' }]), 'archive', ['ARCHIVE_APK']],
    ['자료.zip', zip([{ name: '계약서.pdf.exe', encrypted: true }]), 'archive', ['ARCHIVE_RUNNABLE', 'DISGUISED_NAME', 'ENCRYPTED_ARCHIVE']],
    ['src.zip', zip(['a.js', 'b.js', 'c.ts', 'd.css', 'e.html', 'f.md'].map((name) => ({ name }))), 'archive', []],
  ])('%s', async (name, data, kind, signals) => {
    const facts = await inspect(data, name);
    expect(facts.kind).toBe(kind);
    expect(facts.signals.sort()).toEqual(signals);
  });
});

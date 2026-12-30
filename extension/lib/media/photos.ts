/** 여러 장 캡처와, 팝업에 붙여넣은 캡처를 사진 검사 화면으로 넘기기 */
import { browser } from 'wxt/browser';

export const MAX_PHOTOS = 5;
/** session 저장소는 10MB까지. base64로 바꾸면 3분의 1쯤 커짐 */
const MAX_HANDOFF_BYTES = 7 * 1024 * 1024;

interface Pasted {
  name: string;
  type: string;
  /** data: 주소 */
  url: string;
}

const dataUrl = (f: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(f);
  });

const isPhoto = (f: File) => f.type.startsWith('image/');

/** 한 번에 검사할 것과, 빼놓은 것이 있으면 그 안내. 캡처 이름에는 찍은 때가 들어가므로 이름순으로 이어 읽음 */
export function pickFiles(files: File[]): { picked: File[]; note?: string } {
  if (files.length < 2) return { picked: files };
  if (!files.every(isPhoto)) {
    return { picked: files.slice(0, 1), note: `파일은 하나씩 검사합니다. 나머지 ${files.length - 1}개는 따로 넣으세요.` };
  }
  const sorted = [...files].sort((a, b) => a.name.localeCompare(b.name, 'ko', { numeric: true }));
  if (files.length <= MAX_PHOTOS) return { picked: sorted };
  return {
    picked: sorted.slice(0, MAX_PHOTOS),
    note: `사진은 한 번에 ${MAX_PHOTOS}장까지 읽습니다. 나머지 ${files.length - MAX_PHOTOS}장은 따로 넣으세요.`,
  };
}

/** 메모리(session)에만 잠깐 두고, 받는 화면이 읽자마자 지움. 너무 크면 false */
export async function handOffPhotos(files: File[]): Promise<boolean> {
  if (files.reduce((sum, f) => sum + f.size, 0) > MAX_HANDOFF_BYTES) return false;
  try {
    const pastedPhotos: Pasted[] = await Promise.all(files.map(async (f) => ({ name: f.name, type: f.type, url: await dataUrl(f) })));
    await browser.storage.session.set({ pastedPhotos });
    return true;
  } catch {
    return false;
  }
}

export async function takePhotos(): Promise<File[]> {
  const { pastedPhotos } = await browser.storage.session.get('pastedPhotos');
  if (!Array.isArray(pastedPhotos)) return [];
  await browser.storage.session.remove('pastedPhotos');
  return Promise.all(
    (pastedPhotos as Pasted[]).map(async (p) => new File([await (await fetch(p.url)).blob()], p.name, { type: p.type })),
  );
}

export const pastedPhotos = (data: DataTransfer | null): File[] =>
  // 표나 문서를 복사하면 글과 그림이 함께 옴. 그때는 글을 붙여넣음
  !data || data.types.includes('text/plain') ? [] : [...data.files].filter(isPhoto);

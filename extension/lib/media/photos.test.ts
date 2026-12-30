import { expect, it } from 'vitest';
import { MAX_PHOTOS, pickFiles } from './photos';

const file = (name: string, type = 'image/png') => new File(['x'], name, { type });
const names = (files: File[]) => files.map((f) => f.name);

it('사진 여러 장은 이름순으로 이어 읽는다', () => {
  expect(names(pickFiles([file('캡처 10.png'), file('캡처 2.png')]).picked)).toEqual(['캡처 2.png', '캡처 10.png']);
});

it('빼놓은 것이 있으면 알린다', () => {
  const many = pickFiles(Array.from({ length: MAX_PHOTOS + 2 }, (_, i) => file(`${i}.png`)));
  expect(many.picked).toHaveLength(MAX_PHOTOS);
  expect(many.note).toContain('나머지 2장');
  const mixed = pickFiles([file('a.apk', ''), file('b.png')]);
  expect(names(mixed.picked)).toEqual(['a.apk']);
  expect(mixed.note).toContain('나머지 1개');
});

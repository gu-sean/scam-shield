/**
 * 사진·녹음·파일 검사 화면. 팝업은 파일 고르는 창이 뜨면 닫힐 수 있어 탭에서 띄움
 * - 파일: 여기서만 읽고 특징 코드와 해시만 넘김
 * - 사진: 글자와 QR을 읽어 보여 주고, '검사'를 눌러야 보냄
 * - 녹음(실험): 여기서 받아씀. 음성 모델은 눌러야 내려받음 (lib/media/speech.ts)
 */
import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { browser } from 'wxt/browser';
import { CopyResult, ErrorNote, Icon, TextReports, LinkCard, VerdictCard, type VerdictProps } from '@/components/ui';
import { AUTO_NOTE, FILE_LABEL, LLM_NOTE, notChecked, REPORTED_IDENTIFIER_NOTE, resultText, RISK_LABEL, UNCHECKED_LABEL } from '@/lib/text/copy';
import { inspectFile } from '@/lib/media/file';
import { helpFor, helpForFile } from '@/lib/text/help';
import { shortName } from '@/lib/history';
import { ICONS } from '@/lib/view/icons';
import { readImage } from '@/lib/media/image';
import type { CheckFileReply, CheckLinkReply, CheckTextReply, Message, TextCheckOutcome } from '@/lib/messages';
import { MAX_CHECK, TOO_LONG_NOTE } from '@/lib/text/mask';
import type { LinkOutcome } from '@/lib/site/link';
import { looksLikeTransferProof, qrUrl } from '@/lib/media/ocr-text';
import type { QrMark } from '@/lib/media/qr';
import { pickFiles, takePhotos } from '@/lib/media/photos';
import { getSettings } from '@/lib/settings';
import { LISTEN_FAILED, MODEL_SIZE, modelReady, removeModel, SpeechCanceled, SpeechError, transcribe } from '@/lib/media/speech';
import { isAudioName, MAX_SECONDS } from '@/lib/media/speech-text';

interface Verdict extends VerdictProps {
  hint: string;
  /** 파일의 형식만 보고 속 내용은 읽지 않았음을 알림 */
  contentUnread?: boolean;
  advisory?: { label: string; url: string };
  /** 글 검사일 때만: 신고 버튼에 씀 */
  outcome?: TextCheckOutcome;
  /** QR 속 주소일 때만: 링크 결과 카드로 그림 */
  link?: LinkOutcome;
}

const sizeText = (n: number) =>
  n === 0 ? '0KB' : n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024)).toLocaleString()}KB` : `${(n / 1024 / 1024).toFixed(1)}MB`;
const PERCENT = /\d+%$/;
const TITLE = document.title;
const QR_TITLE = 'QR 코드 속 주소';
const NO_REPLY = '검사 결과를 받지 못했습니다. 다시 시도하세요.';
const advisoryOf = (r: { attribution: string[]; advisory_url: string | null }) =>
  r.advisory_url && r.attribution[0] ? { label: r.attribution[0], url: r.advisory_url } : undefined;

async function checkText(text: string, title: string): Promise<Verdict> {
  const reply: CheckTextReply | undefined = await browser.runtime.sendMessage({ type: 'check-text', text } satisfies Message);
  if (!reply?.ok) throw new Error(reply?.error ?? notChecked(NO_REPLY, 'text'));
  const r = reply.data.result;
  return {
    title,
    risk: r.risk,
    score: r.score,
    summary: r.summary,
    unchecked: r.unchecked,
    help: helpFor(r),
    links: reply.data.links,
    cut: reply.data.cut,
    flag: r.reported_identifier ? REPORTED_IDENTIFIER_NOTE : undefined,
    points: r.signals,
    pointStyle: 'chips',
    actions: r.actions,
    hint: r.llm_used ? `${LLM_NOTE} ${AUTO_NOTE}` : AUTO_NOTE,
    advisory: advisoryOf(r),
    outcome: reply.data,
  };
}

async function checkQr(url: string, title: string): Promise<Verdict> {
  const reply: CheckLinkReply | undefined = await browser.runtime.sendMessage({ type: 'check-link', url } satisfies Message);
  if (!reply?.ok) throw new Error(reply?.error ?? notChecked(NO_REPLY, 'link'));
  const { risk, score } = reply.data.result;
  return { title, risk, score, link: reply.data, points: [], pointStyle: 'list', actions: [], hint: '' };
}

/** 사진 읽기가 이만큼 걸리면 안내를 더함 */
const SLOW_AFTER = 10_000;

export default function App() {
  const [file, setFile] = useState<{ name: string; size: number } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [verdicts, setVerdicts] = useState<Verdict[]>([]);
  const [error, setError] = useState<string | null>(null);
  /** 파일 검사가 서버 문제로 실패했을 때 다시 고르지 않고 이어서 하게 */
  const [retry, setRetry] = useState<File | null>(null);
  const [previews, setPreviews] = useState<string[]>([]);
  /** 여러 개를 넣었는데 다 검사하지 않을 때 */
  const [left, setLeft] = useState<string | null>(null);
  const [read, setRead] = useState<{ text: string; marks: (QrMark & { photo: number })[]; from: '사진' | '녹음'; note?: string } | null>(null);
  const [audio, setAudio] = useState<{ file: File; ready: boolean } | null>(null);
  const [savedModel, setSavedModel] = useState<boolean | 'removed'>(false);
  const stop = useRef<AbortController | null>(null);
  const latest = useRef(0);
  const results = useRef<HTMLDivElement>(null);
  const listenButton = useRef<HTMLButtonElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const readBox = useRef<HTMLTextAreaElement>(null);
  const modelNote = useRef<HTMLParagraphElement>(null);
  const pick = useRef<(files: File[]) => void>(() => {});

  useEffect(() => {
    void modelReady().then(setSavedModel);
    void getSettings().then((s) => document.body.classList.toggle('large', s.largeText));
    void takePhotos().then((photos) => pick.current(photos)); // 팝업에 붙여넣은 캡처
    // 화면 캡처(Win+Shift+S)는 파일 없이 바로 붙여넣음
    const onPaste = (e: ClipboardEvent) => {
      const pasted = [...(e.clipboardData?.files ?? [])];
      if (pasted.length) {
        e.preventDefault();
        pick.current(pasted);
      }
    };
    // 점선 칸을 벗어나 놓아도 받음. 막지 않으면 크롬이 그 파일을 열어 이 화면이 사라짐
    const onDrag = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return;
      e.preventDefault();
      setOver(e.type === 'dragover');
      if (e.type === 'drop') pick.current([...e.dataTransfer.files]);
    };
    const onLeave = (e: DragEvent) => {
      if (!e.relatedTarget) setOver(false); // 창 밖으로 나갔을 때
    };
    document.addEventListener('paste', onPaste);
    document.addEventListener('dragover', onDrag);
    document.addEventListener('drop', onDrag);
    document.addEventListener('dragleave', onLeave);
    return () => {
      document.removeEventListener('paste', onPaste);
      document.removeEventListener('dragover', onDrag);
      document.removeEventListener('drop', onDrag);
      document.removeEventListener('dragleave', onLeave);
    };
  }, []);

  // 오래 걸리는 동안 다른 탭을 보는 사람은 탭 제목으로 앎
  const worst = verdicts[0];
  const news = busy ?? (error ? '검사하지 못했습니다' : worst ? (worst.link?.text.title ?? (worst.unchecked ? UNCHECKED_LABEL : (worst.label ?? RISK_LABEL[worst.risk]))) : read && '다 읽었습니다');
  useEffect(() => {
    document.title = news ? `${news} - Scam Shield` : TITLE;
  }, [news]);

  // 받아쓰기는 녹음 길이만큼 걸림. 실수로 닫아 처음부터 다시 하지 않게 크롬이 한 번 물음
  const listening = audio !== null && busy !== null;
  useEffect(() => {
    if (!listening) return;
    const ask = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', ask);
    return () => window.removeEventListener('beforeunload', ask);
  }, [listening]);

  // 큰 사진이나 느린 컴퓨터에서는 1분 넘게 걸림. 기다리지 않아도 되는 길을 알려 줌
  const readingPhoto = busy !== null && previews.length > 0 && !read && !audio;
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!readingPhoto) return;
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER);
    return () => {
      clearTimeout(timer);
      setSlow(false);
    };
  }, [readingPhoto]);

  useEffect(
    () => () => {
      for (const p of previews) URL.revokeObjectURL(p);
    },
    [previews],
  );

  // 결과는 화면 아래쪽에 생기므로 첫 결과로 옮겨 감
  useEffect(() => {
    if (verdicts.length === 0) return;
    // 다른 탭을 보는 동안에는 부드럽게 옮기는 동작이 멈춰 있음
    const smooth = !document.hidden && !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const first = results.current?.querySelector<HTMLElement>('.result');
    first?.focus({ preventScroll: true });
    // 화면보다 긴 결과를 가운데에 맞추면 판정이 위로 잘려 나감
    const fits = first && first.offsetHeight < window.innerHeight * 0.8;
    first?.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: fits ? 'center' : 'start' });
  }, [verdicts]);

  /** 화면을 바로 바꾸고, 누른 버튼이 사라져 초점을 잃었으면 다음에 누를 곳으로 옮김 */
  const changeAndFocus = (change: () => void, next: { current: HTMLElement | null }) => {
    flushSync(change);
    if (document.activeElement === document.body) next.current?.focus();
  };

  async function open(files: File[]) {
    const { picked: list, note } = pickFiles(files);
    let picked = list[0];
    if (!picked) return;
    const turn = ++latest.current; // 도중에 다른 파일을 고르면 앞의 결과는 버림
    const current = () => turn === latest.current;
    setFile({
      name: list.length > 1 ? `사진 ${list.length}장` : picked.name,
      size: list.reduce((sum, f) => sum + f.size, 0),
    });
    setLeft(note ?? null);
    setVerdicts([]);
    setError(null);
    setRetry(null);
    setRead(null);
    stop.current?.abort();
    const { signal } = (stop.current = new AbortController());
    setAudio(null);
    setPreviews([]);
    setBusy('읽는 중…');
    let failure = '파일을 읽지 못했습니다. 폴더이거나 다른 프로그램이 쓰고 있을 수 있습니다.';
    try {
      if (list.every((f) => f.size === 0)) {
        failure = '빈 파일이라 검사할 내용이 없습니다. 파일을 다시 받아 넣어 보세요.';
        throw new Error(failure);
      }
      let facts = await inspectFile(picked, picked.name);
      const plainPhoto = () => facts.kind === 'image' && facts.signals.length === 0;
      for (const next of list.slice(1)) {
        if (!plainPhoto()) break;
        picked = next;
        facts = await inspectFile(picked, picked.name);
      }
      if (!current()) return;
      if (list.length > 1 && !plainPhoto()) {
        setFile({ name: picked.name, size: picked.size });
        setLeft('사진이 아닌 파일이 섞여 있어 이 파일만 검사합니다. 나머지는 따로 넣으세요.');
      }
      // 사진으로 꾸민 실행 파일은 kind가 image가 아니거나 신호가 있음: 파일로 검사함
      if (plainPhoto()) {
        // 크롬은 아이폰의 HEIC 사진을 열지 못함
        const howTo = (photos: File[]) => photos.some((f) => /\.hei[cf]$/i.test(f.name))
          ? '아이폰 사진 형식(HEIC)은 읽지 못합니다. 휴대폰에서 그 사진을 띄워 화면을 캡처한 뒤 넣거나, JPG로 바꿔 넣으세요.'
          : 'PNG나 JPG로 저장해 다시 넣어 보세요.';
        failure = `사진을 읽지 못했습니다. ${howTo(list)}`;
        setPreviews(list.map((f) => URL.createObjectURL(f)));
        const texts: string[] = [];
        const failed: File[] = [];
        const marks: (QrMark & { photo: number })[] = [];
        const stopped = new Promise<null>((resolve) => signal.addEventListener('abort', () => resolve(null)));
        for (const [i, photo] of list.entries()) {
          const which = list.length > 1 ? `사진 ${i + 1}/${list.length}` : '사진';
          setBusy(`${which}에서 글자를 찾는 중…`);
          const reading = readImage(
            photo,
            (p, again) => !signal.aborted && setBusy(`${which} 속 글자를 ${again ? '한 번 더 ' : ''}읽는 중… ${p}%`),
            signal,
          ).catch(() => null);
          const found = await Promise.race([reading, stopped]);
          if (!current()) return;
          if (signal.aborted) break;
          if (!found) {
            failed.push(photo);
            continue;
          }
          marks.push(...found.qrs.map((qr) => ({ ...qr, photo: texts.length })));
          texts.push(found.text.trim());
        }
        if (failed.length === list.length) throw new Error(failure);
        // 한 장이 깨졌다고 나머지까지 버리지 않음
        if (failed.length) {
          const names = failed.map((f) => `"${shortName(f.name, 40)}"`).join(', ');
          setLeft([note, `읽지 못한 사진 ${failed.length}장은 뺐습니다: ${names}. ${howTo(failed)}`].filter(Boolean).join(' '));
          setPreviews(list.filter((f) => !failed.includes(f)).map((f) => URL.createObjectURL(f)));
        }
        const text = texts.filter(Boolean).join('\n');
        changeAndFocus(() => {
          setRead({ text, marks, from: '사진', note: signal.aborted ? '사진 읽기를 멈췄습니다.' : undefined });
          setBusy(null);
        }, readBox);
      } else if (facts.kind === 'other' && facts.signals.length === 0 && isAudioName(picked.name)) {
        const ready = await modelReady();
        if (current()) setAudio({ file: picked, ready });
      } else {
        failure = notChecked(NO_REPLY, 'file');
        setBusy('검사 중…');
        const reply: CheckFileReply | undefined = await browser.runtime.sendMessage({
          type: 'check-file',
          name: picked.name,
          facts,
        } satisfies Message);
        if (!current()) return;
        if (!reply?.ok) {
          setError(reply?.error ?? failure);
          setRetry(picked);
        } else {
          const r = reply.data;
          const listed = r.hash_checked
            ? '알려진 악성 파일 목록(MalwareBazaar)과도 비교했습니다.'
            : '알려진 악성 파일 목록과는 비교하지 않았습니다.';
          setVerdicts([
            {
              risk: r.risk,
              score: r.score,
              summary: r.summary,
              points: r.reasons.map((x) => x.message),
              pointStyle: 'list',
              label: FILE_LABEL[r.risk],
              actions: r.actions,
              help: helpForFile(r.reasons),
              hint: `${listed} ${AUTO_NOTE}`,
              contentUnread: r.risk === 'low' && facts.kind !== 'archive',
            },
          ]);
        }
      }
    } catch {
      if (current()) {
        setError(failure);
        setPreviews([]); // 깨진 그림 대신 까닭만 보여 줌
      }
    }
    if (current()) setBusy(null);
  }
  pick.current = (f) => void open(f);

  async function listen() {
    if (!audio || busy) return;
    const turn = latest.current;
    const current = () => turn === latest.current;
    stop.current = new AbortController();
    changeAndFocus(() => {
      setError(null);
      setBusy('녹음을 읽는 중…');
    }, cancelButton);
    try {
      const { text, cut } = await transcribe(audio.file, (s) => current() && setBusy(s), stop.current.signal);
      if (current()) {
        const note = cut ? `녹음이 길어 앞 ${MAX_SECONDS / 60}분만 받아썼습니다.` : undefined;
        changeAndFocus(() => {
          setRead({ text, marks: [], from: '녹음', note });
          setAudio(null);
          setBusy(null);
        }, readBox);
      }
    } catch (e) {
      if (current())
        changeAndFocus(() => {
          setBusy(null);
          if (!(e instanceof SpeechCanceled)) setError(e instanceof SpeechError ? e.message : LISTEN_FAILED);
        }, listenButton);
    }
    setSavedModel(await modelReady());
  }

  const qrs = [...new Set(read?.marks.map((m) => m.data))];
  /** 여러 개면 사진 위의 번호와 같은 번호를 붙임 */
  const numbered = (title: string, i: number) => (qrs.length > 1 ? `${i + 1}번 ${title}` : title);
  const qrLinks = qrs.flatMap((qr, i) => {
    const url = qrUrl(qr);
    return url ? [{ url, title: numbered(QR_TITLE, i) }] : [];
  });
  const canCheck = !busy && read !== null && (read.text.trim() !== '' || qrLinks.length > 0);

  async function checkRead() {
    if (!read || !canCheck) return;
    const turn = latest.current;
    setBusy('검사 중…');
    setError(null);
    setVerdicts([]);
    try {
      const jobs = [...qrLinks.map(({ url, title }) => checkQr(url, title)), ...(read.text.trim() ? [checkText(read.text, `${read.from} 속 글`)] : [])];
      const done = await Promise.allSettled(jobs);
      if (turn !== latest.current) return;
      // 하나가 실패해도 나온 결과는 보여 줌. 더 위험한 결과가 먼저
      const got = done.flatMap((d) => (d.status === 'fulfilled' ? [d.value] : []));
      setVerdicts(got.sort((a, b) => b.score - a.score));
      const failed = done.find((d) => d.status === 'rejected');
      if (failed) {
        const why = failed.reason instanceof Error ? failed.reason.message : notChecked(NO_REPLY, 'text');
        setError(got.length ? `${failed === done.at(-1) && read.text.trim() ? '글은' : 'QR 코드는'} 검사하지 못했습니다. ${why}` : why);
      }
    } catch {
      if (turn === latest.current) setError(notChecked(NO_REPLY, 'text'));
    }
    if (turn === latest.current) setBusy(null);
  }

  const photos = previews.length > 0 && (
    <div className="photos">
      {previews.map((src, i) => (
        <span key={src} className="shot">
          <img className="preview" src={src} alt={previews.length > 1 ? `검사할 사진 ${i + 1}` : '검사할 사진'} />
          {/* 오른쪽 목록과 결과의 번호가 사진의 어느 QR인지 */}
          {qrs.length > 1 &&
            read?.marks.map(
              (m, k) =>
                m.photo === i && (
                  <span key={k} className="mark" aria-hidden="true" style={{ left: `${m.x * 100}%`, top: `${m.y * 100}%` }}>
                    {qrs.indexOf(m.data) + 1}
                  </span>
                ),
            )}
        </span>
      ))}
    </div>
  );

  const status = (
    <div role="status">
      {busy && (
        <p className="busy">
          <span className="spinner" aria-hidden="true" />
          {/* 화면 낭독기가 퍼센트가 바뀔 때마다 읽지 않게 */}
          {busy.replace(PERCENT, '')} <span aria-hidden="true">{PERCENT.exec(busy)?.[0]}</span>
          {(audio || (previews.length > 0 && !read)) && (
            <button ref={cancelButton} type="button" className="btn small" onClick={() => stop.current?.abort()}>
              {audio ? '취소' : '그만 읽기'}
            </button>
          )}
        </p>
      )}
      {slow && (
        <p className="slow">
          시간이 걸리고 있습니다. 다른 탭을 보고 계셔도 됩니다. 기다리기 어려우면 "그만 읽기"를 누르고 글을 직접 적으세요.
        </p>
      )}
    </div>
  );

  return (
    <main>
      <header>
        <h1>사진·녹음·파일 검사</h1>
        <p className="lead">고른 것은 이 컴퓨터 안에서만 읽습니다. 파일을 실행하지 않습니다.</p>
      </header>

      <div className="flow">
        <label className={`drop${over ? ' over' : ''}${file ? ' again' : ''}`}>
          <Icon svg={!file || previews.length ? ICONS.image : isAudioName(file.name) ? ICONS.mic : ICONS.file} />
          {file ? (
            <>
              <span className="picked">
                <span className="name" title={file.name}>
                  {shortName(file.name, 80)}
                </span> <small>{sizeText(file.size)}</small>
              </span>
              <span className="btn small">다른 것 고르기</span>
            </>
          ) : (
            <>
              <span>
                <strong>검사할 것을 여기에 놓으세요</strong>
              </span>
              {/* 모양만 버튼: 실제로는 칸 전체를 덮은 파일 입력이 눌림 */}
              <span className="btn primary">내 컴퓨터에서 고르기</span>
              <small>캡처한 화면은 Ctrl + V로 바로 붙여넣을 수 있습니다. 긴 대화는 여러 장을 함께 고르세요</small>
            </>
          )}
          <input
            type="file"
            multiple
            aria-label="검사할 사진, 녹음, 파일 고르기"
            onChange={(e) => {
              void open([...(e.target.files ?? [])]);
              e.target.value = ''; // 같은 파일을 다시 골라도 검사하게
            }}
          />
        </label>

        {!file && (
          <ul className="accepts">
            <li>
              <strong>사진</strong> 대화 캡처나 QR 코드 속 글과 주소를 읽습니다
            </li>
            <li>
              <strong>녹음</strong> 통화 녹음을 글로 받아써 검사합니다
            </li>
            <li>
              <strong>파일</strong> 앱 설치 파일(.apk), 문서, 압축 파일을 살펴봅니다
            </li>
          </ul>
        )}

        {audio && (
          <section className="panel">
            <h2>
              녹음 받아쓰기 <span className="beta">실험</span>
            </h2>
            <ul className="facts">
              <li>이 컴퓨터에서 글로 받아쓴 뒤 검사합니다. 녹음은 보내지 않습니다.</li>
              <li>녹음 길이만큼 걸릴 수 있습니다. 이 탭만 닫지 않으면 다른 탭을 봐도 됩니다.</li>
              <li>잘못 알아듣는 말이 있습니다.</li>
              {!audio.ready && (
                <li>처음 한 번만 받아쓰기 파일({MODEL_SIZE})을 huggingface.co에서 내려받아 이 브라우저에 저장합니다.</li>
              )}
            </ul>
            {/* 진행 상황은 누른 자리에 보여 줌. 아래에 두면 화면 밖으로 밀림 */}
            <div>
              {status}
              {!busy && (
                <button ref={listenButton} type="button" className="btn primary listen" onClick={() => void listen()}>
                  {audio.ready ? '받아쓰기 시작' : `${MODEL_SIZE} 내려받고 받아쓰기`}
                </button>
              )}
            </div>
          </section>
        )}

        {left && <p className="alert notice">{left}</p>}

        {/* 사진이 길거나 여러 장이면 아래쪽은 화면 밖임 */}
        {!read && !audio && status}
        {!read && photos}

        {read && (
          <section className={`panel read${previews.length ? ' with-photo' : ''}`}>
            {photos}
            <div className="fields">
              {qrs.map((qr, i) => (
                <div key={qr} className="qr">
                  <strong>{numbered('QR 코드 내용', i)}</strong>
                  <span>{qr}</span>
                  {!qrUrl(qr) && <small>웹 주소가 아니라서 검사하지 않습니다. 모르는 곳의 QR이면 쓰지 마세요.</small>}
                </div>
              ))}
              <label htmlFor="read-text">{read.from === '사진' ? '사진에서 읽은 글' : '녹음을 받아쓴 글'}</label>
              <textarea
                ref={readBox}
                id="read-text"
                rows={6}
                value={read.text}
                readOnly={busy !== null} // 검사하는 사이에 고치면 고친 글에 앞 글의 결과가 붙음
                aria-describedby="read-note"
                placeholder="읽은 글이 없습니다"
                onChange={(e) => {
                  setRead({ ...read, text: e.target.value });
                  setVerdicts([]); // 고친 글과 앞의 결과가 어긋나지 않게
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) void checkRead();
                }}
              />
              <p id="read-note" className="note">
                {read.note}{' '}
                {!read.text.trim() && qrLinks.length > 0 ? (
                  'QR 코드만 읽었습니다. "사기인지 검사"를 누르면 그 주소를 검사합니다. '
                ) : !read.text.trim() ? (
                  read.from === '사진' ? (
                    '글자가 크고 또렷한 캡처를 쓰거나, 내용을 위 칸에 직접 적어 주세요.'
                  ) : (
                    '말소리가 또렷한 녹음을 쓰거나, 내용을 위 칸에 직접 적어 주세요.'
                  )
                ) : /[a-z]\.[a-z]|\d{3}/i.test(read.text) ? (
                  <>
                    <strong>링크 주소와 번호</strong>가 맞는지 확인하고 틀리면
                  </>
                ) : (
                  '잘못 읽은 곳이 있으면'
                )}{' '}
                {read.text.trim() && '고치세요. '}전화·계좌번호는 가리고 보냅니다.
                {read.text.trim().length > MAX_CHECK && ` ${TOO_LONG_NOTE}`}
              </p>
              {read.from === '사진' && looksLikeTransferProof(read.text) && (
                <p className="alert notice">
                  송금·입금 확인 화면으로 보입니다. 이런 캡처는 쉽게 꾸밀 수 있고 이 검사로 진짜인지 가릴 수 없습니다. 내
                  은행 앱에서 입금을 확인하기 전에는 물건을 보내지 마세요.
                </p>
              )}
              <button
                type="button"
                className="btn primary check-read"
                disabled={!canCheck}
                title="Ctrl + Enter"
                onClick={() => void checkRead()}
              >
                사기인지 검사
              </button>
            </div>
          </section>
        )}

        {read && status}
        {error && <ErrorNote>{error}</ErrorNote>}
        {retry && (
          <button type="button" className="btn small retry" autoFocus onClick={() => void open([retry])}>
            다시 시도
          </button>
        )}
        <div ref={results} className="results">
          {verdicts.length > 1 && <p className="count">결과가 {verdicts.length}개입니다. 위험한 것부터 보여 줍니다.</p>}
          {verdicts.map(({ hint, contentUnread, advisory, outcome, link, ...card }) =>
            link ? (
              <LinkCard key={card.title} title={card.title} outcome={link} />
            ) : (
              <VerdictCard key={card.title ?? 'file'} {...card}>
                {contentUnread && (
                  <p className="alert notice">
                    파일 속 글은 읽지 않았습니다. 돈이나 개인정보를 요구하는 내용이면, 그 부분을 캡처해 여기에 넣어
                    검사하세요.
                  </p>
                )}
                <div className="foot">
                  {outcome ? (
                    <TextReports outcome={outcome} />
                  ) : (
                    <div className="links">
                      <CopyResult text={resultText(card)} />
                    </div>
                  )}
                  <p className="note">
                    {hint}{' '}
                    {advisory && (
                      <a href={advisory.url} target="_blank" rel="noopener noreferrer">
                        {advisory.label}
                      </a>
                    )}
                  </p>
                </div>
              </VerdictCard>
            ),
          )}
        </div>
      </div>

      <section>
        <h2>서버로 보내는 정보</h2>
        <ul className="facts">
          <li>
            <strong>사진·녹음</strong>: "사기인지 검사"를 누를 때만, 읽은 글(번호를 가린 것)과 QR 속 주소를 보냅니다.
            사진과 녹음은 보내지 않습니다.
          </li>
          <li>
            <strong>파일</strong>: 파일을 바꾼 값(해시)·형식·수상한 점만 보냅니다. 이 값으로 내용을 되살릴&nbsp;수&nbsp;없고, 악성
            파일 목록(abuse.ch MalwareBazaar)에서 찾아보는 데 씁니다.
          </li>
        </ul>
        {savedModel === 'removed' && (
          <p ref={modelNote} className="note saved-model" role="status" tabIndex={-1}>
            받아쓰기 파일을 지웠습니다.
          </p>
        )}
        {savedModel === true && (
          <p className="saved-model">
            <span className="note">받아쓰기 파일({MODEL_SIZE})이 이 브라우저에 저장돼 있습니다.</span>
            <button
              type="button"
              className="btn small"
              disabled={busy !== null}
              onClick={() =>
                void removeModel().then(() => {
                  changeAndFocus(() => {
                    setSavedModel('removed');
                    setAudio((a) => a && { ...a, ready: false });
                  }, modelNote);
                })
              }
            >
              지우기
            </button>
          </p>
        )}
      </section>
    </main>
  );
}

/**
 * 사진·녹음·파일 검사 화면. 팝업은 파일 고르는 창이 뜨면 닫힐 수 있어 따로 탭으로 연다.
 * - 파일: 이 화면 안에서만 읽고, 백그라운드로는 특징 코드와 해시만 넘긴다.
 * - 사진: 글자와 QR을 이 화면 안에서 읽어 보여 주고, 사용자가 '검사'를 눌러야 그 글을 보낸다.
 * - 녹음(실험): 이 화면 안에서 받아쓴다. 음성 모델은 사용자가 눌러야 내려받는다 (lib/speech.ts).
 */
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { browser } from 'wxt/browser';
import type { Risk } from '@/lib/api';
import { actionsHeading, RISK_LABEL } from '@/lib/copy';
import { inspectFile } from '@/lib/file';
import { RISK_ICON } from '@/lib/icons';
import { readImage } from '@/lib/image';
import type { CheckFileReply, CheckTextReply, CheckUrlReply, Message } from '@/lib/messages';
import { looksLikeTransferProof, qrUrl } from '@/lib/ocr-text';
import { getSettings } from '@/lib/settings';
import { MODEL_SIZE, modelReady, removeModel, SpeechError, transcribe } from '@/lib/speech';
import { isAudioName, MAX_SECONDS } from '@/lib/speech-text';

interface Verdict {
  title?: string;
  risk: Risk;
  score: number;
  summary?: string;
  points: string[];
  actions: string[];
  hint: string;
  advisory?: { label: string; url: string };
}

const sizeText = (n: number) =>
  n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024)).toLocaleString()}KB` : `${(n / 1024 / 1024).toFixed(1)}MB`;
const NO_REPLY = '검사 결과를 받지 못했습니다. 다시 시도하세요.';
const AUTO_HINT = '자동 판단이므로 틀릴 수 있습니다.';
const advisoryOf = (r: { attribution: string[]; advisory_url: string | null }) =>
  r.advisory_url && r.attribution[0] ? { label: r.attribution[0], url: r.advisory_url } : undefined;

async function checkText(text: string, title: string): Promise<Verdict> {
  const reply: CheckTextReply | undefined = await browser.runtime.sendMessage({ type: 'check-text', text } satisfies Message);
  if (!reply?.ok) throw new Error(reply?.error ?? NO_REPLY);
  const r = reply.data.result;
  return {
    title,
    risk: r.risk,
    score: r.score,
    summary: r.summary,
    points: r.signals,
    actions: r.actions,
    hint: r.llm_used ? `AI가 문맥을 함께 판단했습니다. ${AUTO_HINT}` : AUTO_HINT,
    advisory: advisoryOf(r),
  };
}

async function checkQr(url: string): Promise<Verdict> {
  const reply: CheckUrlReply | undefined = await browser.runtime.sendMessage({
    type: 'check-url',
    url,
    localSignals: [],
  } satisfies Message);
  if (!reply?.ok) throw new Error(reply?.error ?? NO_REPLY);
  const r = reply.data;
  return {
    title: 'QR 코드 속 주소',
    risk: r.risk,
    score: r.score,
    summary: r.risk === 'low' ? '이 주소에서 위험한 점을 찾지 못했습니다' : '이 QR 코드로 접속하지 마세요',
    points: r.reasons.map((x) => x.message),
    actions: [
      r.official_url
        ? `공식 사이트(${r.official_url})에 직접 접속해 확인하세요`
        : 'QR 대신 그 기관·회사의 공식 앱이나 홈페이지를 직접 여세요',
      'QR로 연 화면에 카드 번호·비밀번호·인증번호를 넣지 마세요',
    ],
    hint: AUTO_HINT,
    advisory: advisoryOf(r),
  };
}

function Card({ v }: { v: Verdict }) {
  return (
    <section className={`verdict-card ${v.risk}`}>
      {v.title && <p className="card-title">{v.title}</p>}
      <h2>
        <span aria-hidden="true" dangerouslySetInnerHTML={{ __html: RISK_ICON[v.risk] }} />
        {RISK_LABEL[v.risk]}
        <small>{v.score}점</small>
      </h2>
      {v.summary && <p className="summary">{v.summary}</p>}
      {v.points.length > 0 && (
        <ul className="facts">
          {v.points.map((p) => (
            <li key={p}>{p}</li>
          ))}
        </ul>
      )}
      <h3>{actionsHeading(v.risk)}</h3>
      <ol className="facts">
        {v.actions.map((a) => (
          <li key={a}>{a}</li>
        ))}
      </ol>
      <p className="hint">
        {v.hint}{' '}
        {v.advisory && (
          <a href={v.advisory.url} target="_blank" rel="noopener noreferrer">
            {v.advisory.label}
          </a>
        )}
      </p>
    </section>
  );
}

const Alert = ({ children }: { children: ReactNode }) => (
  <p className="error" role="alert">
    {children}
  </p>
);

export default function App() {
  const [file, setFile] = useState<{ name: string; size: number } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [verdicts, setVerdicts] = useState<Verdict[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [read, setRead] = useState<{ text: string; qr: string | null; from: '사진' | '녹음'; note?: string } | null>(null);
  const [audio, setAudio] = useState<{ file: File; ready: boolean } | null>(null);
  const [savedModel, setSavedModel] = useState(false);
  const stop = useRef<AbortController | null>(null);
  const latest = useRef(0);
  const pick = useRef<(f: File | undefined) => void>(() => {});

  useEffect(() => {
    void modelReady().then(setSavedModel);
    void getSettings().then((s) => document.body.classList.toggle('large', s.largeText));
    // 화면 캡처(Win+Shift+S)는 파일 없이 바로 붙여 넣는다
    const onPaste = (e: ClipboardEvent) => {
      const pasted = e.clipboardData?.files[0];
      if (pasted) {
        e.preventDefault();
        pick.current(pasted);
      }
    };
    document.addEventListener('paste', onPaste);
    return () => document.removeEventListener('paste', onPaste);
  }, []);

  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);

  async function open(picked: File | undefined) {
    if (!picked) return;
    const turn = ++latest.current; // 도중에 다른 파일을 고르면 앞의 결과는 버린다
    const current = () => turn === latest.current;
    setFile({ name: picked.name, size: picked.size });
    setVerdicts([]);
    setError(null);
    setRead(null);
    stop.current?.abort();
    setAudio(null);
    setPreview(null);
    setBusy('읽는 중…');
    let failure = '파일을 읽지 못했습니다. 폴더이거나 다른 프로그램이 쓰고 있을 수 있습니다.';
    try {
      const facts = await inspectFile(picked, picked.name);
      if (!current()) return;
      // 사진으로 꾸민 실행 파일은 kind가 image가 아니거나 신호가 있다: 파일로 검사한다
      if (facts.kind === 'image' && facts.signals.length === 0) {
        failure = '사진을 읽지 못했습니다. PNG나 JPG로 저장해 다시 넣어 보세요.';
        setPreview(URL.createObjectURL(picked));
        setBusy('사진 속 글자를 읽는 중…');
        const found = await readImage(picked, (p) => current() && setBusy(`사진 속 글자를 읽는 중… ${p}%`));
        if (current()) setRead({ ...found, from: '사진' });
      } else if (facts.kind === 'other' && facts.signals.length === 0 && isAudioName(picked.name)) {
        const ready = await modelReady();
        if (current()) setAudio({ file: picked, ready });
      } else {
        failure = NO_REPLY;
        setBusy('검사 중…');
        const reply: CheckFileReply | undefined = await browser.runtime.sendMessage({
          type: 'check-file',
          name: picked.name,
          facts,
        } satisfies Message);
        if (!current()) return;
        if (!reply?.ok) setError(reply?.error ?? NO_REPLY);
        else {
          const r = reply.data;
          const listed = r.hash_checked
            ? '알려진 악성 파일 목록(MalwareBazaar)과도 비교했습니다.'
            : '알려진 악성 파일 목록과는 비교하지 않았습니다.';
          setVerdicts([{ ...r, points: r.reasons.map((x) => x.message), hint: `${listed} ${AUTO_HINT}` }]);
        }
      }
    } catch {
      if (current()) setError(failure);
    }
    if (current()) setBusy(null);
  }
  pick.current = (f) => void open(f);

  async function listen() {
    if (!audio || busy) return;
    const turn = latest.current;
    const current = () => turn === latest.current;
    stop.current = new AbortController();
    setError(null);
    setBusy('녹음을 읽는 중…');
    try {
      const { text, cut } = await transcribe(audio.file, (s) => current() && setBusy(s), stop.current.signal);
      if (current()) {
        const note = cut ? `녹음이 길어 앞 ${MAX_SECONDS / 60}분만 받아썼습니다.` : undefined;
        setRead({ text, qr: null, from: '녹음', note });
        setAudio(null);
      }
    } catch (e) {
      if (current()) setError(e instanceof SpeechError ? e.message : '녹음을 받아쓰지 못했습니다.');
    }
    if (current()) setBusy(null);
    setSavedModel(await modelReady());
  }

  const link = read?.qr ? qrUrl(read.qr) : null;
  const canCheck = !busy && read !== null && (read.text.trim() !== '' || link !== null);

  async function checkRead() {
    if (!read || !canCheck) return;
    const turn = latest.current;
    setBusy('검사 중…');
    setError(null);
    setVerdicts([]);
    try {
      const jobs = [...(link ? [checkQr(link)] : []), ...(read.text.trim() ? [checkText(read.text, `${read.from} 속 글`)] : [])];
      const done = await Promise.all(jobs);
      if (turn === latest.current) setVerdicts(done);
    } catch (e) {
      if (turn === latest.current) setError(e instanceof Error ? e.message : NO_REPLY);
    }
    if (turn === latest.current) setBusy(null);
  }

  return (
    <main>
      <header className="hero">
        <img src="/icon/128.png" alt="" width={64} height={64} />
        <div>
          <h1>사진·녹음·파일 검사</h1>
          <p className="lead">
            문자·채팅을 캡처한 사진이나 QR 코드, 통화 녹음, 받은 앱 설치 파일(.apk)·압축 파일·문서를 검사합니다. 파일을
            실행하지 않고 읽기만 합니다.
          </p>
        </div>
      </header>

      <label
        className={`drop${over ? ' over' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void open(e.dataTransfer.files[0]);
        }}
      >
        <strong>사진, 녹음, 파일을 끌어다 놓거나 눌러서 고르세요</strong>
        <span>캡처한 화면은 Ctrl + V로 바로 붙여 넣을 수 있습니다</span>
        <span>사진, 녹음, 파일은 이 컴퓨터 밖으로 보내지 않습니다</span>
        <input
          type="file"
          onChange={(e) => {
            void open(e.target.files?.[0]);
            e.target.value = ''; // 같은 파일을 다시 골라도 검사하게
          }}
        />
      </label>

      {file && (
        <p className="picked">
          <span className="name">{file.name}</span> <small>{sizeText(file.size)}</small>
        </p>
      )}
      {preview && <img className="preview" src={preview} alt="검사할 사진" />}

      {audio && (
        <section className="read">
          <p className="hint">
            <strong>녹음 검사 (실험)</strong>: 이 컴퓨터에서 녹음을 글로 받아쓴 뒤 검사합니다. 녹음 길이만큼 걸릴 수 있고,
            잘못 알아듣는 말이 있습니다.
            {!audio.ready &&
              ` 처음 한 번은 받아쓰기 파일(${MODEL_SIZE})을 huggingface.co에서 내려받아 이 브라우저에 저장합니다. 녹음은 보내지 않습니다.`}
          </p>
          <button type="button" className="listen" disabled={busy !== null} onClick={() => void listen()}>
            {audio.ready ? '받아쓰기 시작' : `${MODEL_SIZE} 내려받고 받아쓰기`}
          </button>
        </section>
      )}

      {read && (
        <section className="read">
          {read.qr && (
            <p className="qr">
              <strong>QR 코드 내용</strong>
              <span>{read.qr}</span>
              {!link && <small>웹 주소가 아니라서 검사하지 않습니다. 모르는 곳의 QR이면 쓰지 마세요.</small>}
            </p>
          )}
          <label htmlFor="read-text">
            <strong>{read.from === '사진' ? '사진에서 읽은 글' : '녹음을 받아쓴 글'}</strong>
          </label>
          <textarea
            id="read-text"
            rows={7}
            value={read.text}
            placeholder="내용을 찾지 못했습니다. 직접 적어도 됩니다"
            onChange={(e) => setRead({ ...read, text: e.target.value })}
          />
          <p className="hint">
            {read.note} 틀린 곳이 있으면 고치세요. 특히 <strong>링크 주소와 번호</strong>를 확인하세요. 검사를 누르면
            전화·계좌번호를 가린 이 글만 보냅니다.
          </p>
          {read.from === '사진' && looksLikeTransferProof(read.text) && (
            <p className="notice">
              송금·입금 확인 화면으로 보입니다. 이런 캡처는 쉽게 만들 수 있고, 이 검사로 진짜인지 가릴 수 없습니다. 내
              은행 앱에서 돈이 실제로 들어왔는지 확인하기 전에는 물건을 보내지 마세요.
            </p>
          )}
          <button type="button" className="check-read" disabled={!canCheck} onClick={() => void checkRead()}>
            사기 의심 검사
          </button>
        </section>
      )}

      <div aria-live="polite">
        {busy && (
          <p className="busy" role="status">
            {busy}{' '}
            {audio && (
              <button type="button" className="cancel" onClick={() => stop.current?.abort()}>
                취소
              </button>
            )}
          </p>
        )}
        {error && <Alert>{error}</Alert>}
        {verdicts.map((v) => (
          <Card key={v.title ?? 'file'} v={v} />
        ))}
      </div>

      <section>
        <h2>서버로 보내는 것</h2>
        <ul className="facts">
          <li>
            <strong>사진</strong>: 사진은 보내지 않습니다. "사기 의심 검사"를 누를 때만, 읽은 글(번호를 가린 것)과 QR
            코드 속 주소를 보냅니다.
          </li>
          <li>
            <strong>녹음</strong>: 녹음은 보내지 않습니다. 검사를 누를 때만, 받아쓴 글(번호를 가린 것)을 보냅니다.
            {savedModel && (
              <>
                {' '}
                <button
                  type="button"
                  className="cancel"
                  disabled={busy !== null}
                  onClick={() =>
                    void removeModel().then(() => {
                      setSavedModel(false);
                      setAudio((a) => a && { ...a, ready: false });
                    })
                  }
                >
                  내려받은 받아쓰기 파일 지우기
                </button>
              </>
            )}
          </li>
          <li>
            <strong>파일</strong>: 파일의 지문(SHA-256 해시)과 형식, 어떤 점이 수상한지만 보냅니다. 지문으로 내용을
            되살릴 수는 없습니다. 앱·프로그램·압축 파일·문서의 지문은 악성 파일 목록(abuse.ch MalwareBazaar)에서
            찾아봅니다.
          </li>
        </ul>
      </section>
    </main>
  );
}

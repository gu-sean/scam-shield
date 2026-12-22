import { useEffect, useRef, useState } from 'react';
import { browser } from 'wxt/browser';
import {
  actionsHeading,
  FEEDBACK_LABEL,
  LLM_NOTE,
  REPORT_IDENTIFIER_LABEL,
  REPORT_IDENTIFIER_NOTE,
  REPORTED_IDENTIFIER_NOTE,
  reportStatus,
  RISK_LABEL,
  timeAgo,
} from '@/lib/copy';
import { RISK_ICON } from '@/lib/icons';
import type { CheckTextReply, Message, ReportReply, TextCheckOutcome } from '@/lib/messages';
import { clearHistory, getHistory, type HistoryEntry } from '@/lib/history';
import { MAX_TEXT } from '@/lib/mask';
import { getLlmConfig, PROVIDERS, type LlmProvider } from '@/lib/llm';
import { getSettings, saveSettings, type Settings } from '@/lib/settings';

/** 코드에 박힌 아이콘 문자열만 넣는다 (lib/icons.ts) */
function Icon({ svg, className }: { svg: string; className?: string }) {
  return <span className={className} aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg }} />;
}

/** 한 번 누르면 보내고 결과 문구로 바뀌는 신고 버튼 */
function ReportButton({ label, message }: { label: string; message: Message }) {
  const [status, setStatus] = useState<string | null>(null);
  async function send() {
    setStatus('보내는 중…');
    const reply: ReportReply | undefined = await browser.runtime.sendMessage(message).catch(() => undefined);
    setStatus(reportStatus(reply));
  }
  return (
    <button type="button" className="ghost" disabled={status !== null} onClick={send}>
      {status ?? label}
    </button>
  );
}

function Switch({ checked, onChange, children }: { checked: boolean; onChange: () => void; children: React.ReactNode }) {
  return (
    <label className="switch">
      <span>{children}</span>
      <input type="checkbox" role="switch" checked={checked} onChange={onChange} />
    </label>
  );
}

export default function App() {
  const [settings, setSettings] = useState<Settings | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<TextCheckOutcome | null>(null);
  const result = outcome?.result ?? null;
  const [error, setError] = useState<string | null>(null);

  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [llm, setLlm] = useState<LlmProvider | null>(null);
  const resultRef = useRef<HTMLElement>(null);

  useEffect(() => {
    void getSettings().then(setSettings);
    void getHistory().then(setHistory);
    void getLlmConfig().then((c) => setLlm(c?.provider ?? null));
  }, []);

  useEffect(() => {
    document.body.classList.toggle('large', settings?.largeText ?? false);
  }, [settings?.largeText]);

  // 팝업은 높이가 600px로 막혀 있어 결과가 입력칸 아래로 밀린다. 결과가 나오면 보이는 곳으로 올린다
  useEffect(() => {
    if (!outcome) return;
    const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    resultRef.current?.scrollIntoView({ behavior: smooth ? 'smooth' : 'auto', block: 'start' });
  }, [outcome]);

  async function toggleLargeText() {
    if (!settings) return;
    setSettings(await saveSettings({ largeText: !settings.largeText }));
  }

  async function toggleAutoCheck() {
    if (!settings) return;
    setSettings(await saveSettings({ autoCheck: !settings.autoCheck }));
  }

  async function togglePageCheck() {
    if (!settings) return;
    setSettings(await saveSettings({ pageCheck: !settings.pageCheck }));
  }

  async function untrust(host: string) {
    if (!settings) return;
    setSettings(await saveSettings({ allowlist: settings.allowlist.filter((h) => h !== host) }));
  }

  const length = text.trim().length;
  const canCheck = !busy && length > 0;

  function clearInput() {
    setText('');
    setOutcome(null);
    setError(null);
  }

  async function check() {
    if (!canCheck) return;
    setBusy(true);
    setError(null);
    setOutcome(null);
    const reply: CheckTextReply = await browser.runtime.sendMessage({ type: 'check-text', text } satisfies Message);
    setBusy(false);
    if (reply.ok) setOutcome(reply.data);
    else setError(reply.error);
    setHistory(await getHistory());
  }

  return (
    <main>
      <header className="top">
        <img src="/icon/32.png" alt="" width={28} height={28} />
        <div>
          <h1>Scam Shield</h1>
          <p>문자·채팅 사기 의심 검사</p>
        </div>
        {settings && (
          <span className={`status ${settings.autoCheck ? 'on' : 'off'}`}>
            {settings.autoCheck ? '사이트 보호 중' : '자동 검사 꺼짐'}
          </span>
        )}
      </header>

      <section className="card ask">
        <label htmlFor="message" className="field-label">
          의심되는 문자나 채팅을 붙여넣으세요 (대화 여러 줄도 됩니다)
        </label>
        <textarea
          id="message"
          value={text}
          rows={5}
          placeholder="예: 엄마 나 폰 고장나서 이 번호로 연락해"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) void check();
          }}
        />
        <div className="field-meta">
          <span>전화·계좌번호는 가린 뒤 분석합니다</span>
          <span className="meta-right">
            {text && (
              <button type="button" className="link" onClick={clearInput}>
                지우기
              </button>
            )}
            <span className={length > MAX_TEXT ? 'over' : undefined}>
              {length.toLocaleString()}/{MAX_TEXT.toLocaleString()}
            </span>
          </span>
        </div>
        {length > MAX_TEXT && (
          <p className="hint">{MAX_TEXT.toLocaleString()}자가 넘어 마지막 부분(최근 대화)만 검사합니다.</p>
        )}
        <button type="button" className="primary" disabled={!canCheck} aria-busy={busy} onClick={check}>
          {busy && <span className="spinner" aria-hidden="true" />}
          {busy ? '검사 중…' : '사기 의심 검사'}
        </button>
        <p className="kbd-hint">Ctrl + Enter로도 검사할 수 있습니다</p>
        <div className="file-row">
          <span>캡처·통화 녹음·받은 파일</span>
          <button
            type="button"
            className="ghost"
            onClick={() => void browser.tabs.create({ url: browser.runtime.getURL('/file.html') })}
          >
            열어서 검사
          </button>
        </div>
      </section>

      {error && (
        <p className="error" role="alert">
          <strong>검사하지 못했습니다.</strong> {error}
        </p>
      )}

      {result && (
        <section ref={resultRef} className={`result ${result.risk}`} aria-live="polite">
          <div className="verdict">
            <Icon svg={RISK_ICON[result.risk]} className="verdict-icon" />
            <strong>{RISK_LABEL[result.risk]}</strong>
            <span className="score">{result.score}점</span>
          </div>
          <div className="meter" role="img" aria-label={`위험 점수 100점 중 ${result.score}점`}>
            <span style={{ width: `${Math.max(3, Math.min(100, result.score))}%` }} />
          </div>
          <p className="summary">{result.summary}</p>
          {result.reported_identifier && <p className="flag">{REPORTED_IDENTIFIER_NOTE}</p>}
          {result.signals.length > 0 && (
            <ul className="chips" aria-label="발견한 신호">
              {result.signals.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ul>
          )}
          {result.llm_used && <p className="note">{LLM_NOTE}</p>}
          {outcome?.llmError && <p className="note">내 AI 키로 판단하지 못했습니다: {outcome.llmError}</p>}
          {/* 할 일을 사례보다 먼저: 사례 발췌가 길면 정작 해야 할 일이 아래로 밀린다 */}
          <h3>{actionsHeading(result.risk)}</h3>
          <ol className="actions">
            {result.actions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ol>
          {result.similar_cases.length > 0 && (
            <>
              <h3>비슷한 실제 사례</h3>
              <ul className="cases">
                {result.similar_cases.map((c) => (
                  <li key={c.url}>
                    <a href={c.url} target="_blank" rel="noopener noreferrer">
                      {c.title}
                    </a>
                    <p className="excerpt">"{c.excerpt}"</p>
                    <p className="note">출처: {c.source}</p>
                  </li>
                ))}
              </ul>
            </>
          )}
          {outcome && (
            <div className="reports">
              <ReportButton
                key={`fb-${outcome.masked}`}
                label={FEEDBACK_LABEL[result.risk === 'low' ? 'false_negative' : 'false_positive']}
                message={{
                  type: 'send-feedback',
                  kind: result.risk === 'low' ? 'false_negative' : 'false_positive',
                  target: 'text',
                  input: outcome.masked,
                }}
              />
              {outcome.identifiers.length > 0 && (
                <ReportButton
                  key={`id-${outcome.masked}`}
                  label={REPORT_IDENTIFIER_LABEL}
                  message={{ type: 'report-identifiers', identifiers: outcome.identifiers }}
                />
              )}
            </div>
          )}
          {outcome && outcome.identifiers.length > 0 && <p className="note">{REPORT_IDENTIFIER_NOTE}</p>}
        </section>
      )}

      {history.length > 0 && (
        <details className="panel history">
          <summary>
            최근 검사 <span className="count">{history.length}</span>
          </summary>
          <ul>
            {history.map((h) => (
              <li key={`${h.at}-${h.label}`}>
                <span className={`badge ${h.risk}`}>{RISK_LABEL[h.risk]}</span>
                <span className="label" title={h.label}>
                  {h.label}
                </span>
                <time dateTime={new Date(h.at).toISOString()} title={new Date(h.at).toLocaleString('ko-KR')}>
                  {timeAgo(h.at)}
                </time>
              </li>
            ))}
          </ul>
          <div className="panel-foot">
            <span className="note">이 브라우저에만 저장됩니다. 주소는 사이트 이름만 남깁니다.</span>
            <button type="button" className="link" onClick={() => void clearHistory().then(() => setHistory([]))}>
              기록 지우기
            </button>
          </div>
        </details>
      )}

      {settings && settings.allowlist.length > 0 && (
        <details className="panel allowlist">
          <summary>
            믿기로 한 사이트 <span className="count">{settings.allowlist.length}</span>
          </summary>
          <ul>
            {settings.allowlist.map((host) => (
              <li key={host}>
                <span className="label">{host}</span>
                <button type="button" className="link" onClick={() => void untrust(host)}>
                  해제
                </button>
              </li>
            ))}
          </ul>
          <p className="note">여기 있는 사이트는 자동 검사하지 않습니다.</p>
        </details>
      )}

      <section className="panel settings" aria-labelledby="settings-title">
        <h2 id="settings-title">설정</h2>
        <Switch checked={settings?.autoCheck ?? true} onChange={toggleAutoCheck}>
          방문하는 사이트 자동 검사
        </Switch>
        {settings?.autoCheck && (
          <Switch checked={settings.pageCheck} onChange={togglePageCheck}>
            가짜 로그인 화면 찾기
            <small>페이지 안은 이 브라우저에서만 봅니다</small>
          </Switch>
        )}
        <Switch checked={settings?.largeText ?? false} onChange={toggleLargeText}>
          큰 글씨로 보기
        </Switch>
        <div className="setting-row">
          <span>
            AI 정밀 판정
            <small>{llm ? `내 키 · ${PROVIDERS[llm].name}` : '꺼짐 · 내 AI 키를 연결하면 켜집니다'}</small>
          </span>
          <button type="button" className="link" onClick={() => void browser.runtime.openOptionsPage()}>
            {llm ? '설정' : '연결하기'}
          </button>
        </div>
      </section>

      <footer>
        <p>웹페이지 글을 드래그한 뒤 우클릭 → "사기 의심 검사"로도 쓸 수 있습니다.</p>
        {/* Safe Browsing을 쓰므로 보호가 완전하지 않다는 고지는 남긴다 */}
        <p>위험 사이트 목록과 Google 세이프 브라우징을 쓰지만, 자동 판단이라 틀리거나 놓칠 수 있습니다.</p>
      </footer>
    </main>
  );
}

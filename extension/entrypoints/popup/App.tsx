import { type ReactNode, type RefObject, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { browser } from 'wxt/browser';
import { splitHost } from '@/lib/site/domain';
import { ErrorNote, HelpLink, Icon, LinkCard, ReportButton, showOpened, Switch, TextReports, VerdictCard } from '@/components/ui';
import { actionsHeading, AUTO_NOTE, glue, isUnchecked, LLM_NOTE, notChecked, pointsHeading, REPORT_SITE_LABEL, REPORTED_IDENTIFIER_NOTE, RISK_SHORT, showsScore, timeAgo, type Tone, UNCHECKED_SHORT } from '@/lib/text/copy';
import { clearHistory, getHistory, type HistoryEntry, removeHistory, restoreHistory, shortName, titleOf } from '@/lib/history';
import { ICONS, TONE_ICON } from '@/lib/view/icons';
import { forgetCheck, getKeptCheck, keepCheck } from '@/lib/kept';
import { type LinkOutcome, onlyLink } from '@/lib/site/link';
import { getLlmConfig, type LlmProvider, PROVIDERS } from '@/lib/text/llm';
import { helpFor } from '@/lib/text/help';
import { MAX_CHECK, TOO_LONG_NOTE } from '@/lib/text/mask';
import type { CheckLinkReply, CheckTextReply, Message, TextCheckOutcome } from '@/lib/messages';
import { handOffPhotos, pastedPhotos } from '@/lib/media/photos';
import { afterReload, type CurrentSite, currentSite, type SiteState } from '@/lib/site/site';
import { getSettings, saveSettings, type Settings } from '@/lib/settings';

type View = 'check' | 'history' | 'settings';
/** 기록 줄의 짧은 판정. 위험한 것은 종류가 달라도 같은 말로 적어 훑어보기 쉽게 함 */
const shortLabel = (h: HistoryEntry) =>
  h.unchecked ? (h.title ?? UNCHECKED_SHORT) : h.risk === 'low' ? (h.title ?? RISK_SHORT.low) : h.kind === 'file' && h.risk === 'high' ? '위험한 파일' : RISK_SHORT[h.risk];

const KINDS = { url: '사이트', link: '링크', text: '글', file: '파일' } as const;
const HELP_BY_KIND = { url: 'info', link: 'info', text: 'money', file: 'info' } as const;
const EXAMPLE = '엄마 나 폰 고장나서 친구 폰으로 연락해. 급하게 100만 원만 이 계좌로 보내줘';

const openPage = (path: '/file.html' | '/welcome.html#guide') =>
  void browser.tabs.create({ url: browser.runtime.getURL(path) });

/** 누른 버튼이 사라지면 초점도 사라져 키보드로는 처음부터 다시 찾아가야 함. 가까운 곳으로 옮김 */
const refocus = (find: () => HTMLElement | null | undefined) => {
  if (document.activeElement === document.body) find()?.focus();
};

export default function App() {
  const [view, setView] = useState<View>('check');
  /** 검사 결과의 색. 결과가 없으면 null */
  const [result, setResult] = useState<Tone | null>(null);
  const startOver = useRef<() => void>(() => {});
  const [settings, setSettings] = useState<Settings | null>(null);
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [cleared, setCleared] = useState<HistoryEntry[]>([]);
  /** undefined: 아직 알아보는 중 */
  const [site, setSite] = useState<CurrentSite | null | undefined>();
  const [recheck, setRecheck] = useState(false);
  const [llm, setLlm] = useState<LlmProvider | null>(null);

  useEffect(() => {
    void getSettings().then(setSettings);
    void getHistory().then(setHistory);
    void getLlmConfig().then((c) => setLlm(c?.provider ?? null));
  }, []);

  useEffect(() => {
    document.body.classList.toggle('large', settings?.largeText ?? false);
  }, [settings?.largeText]);

  useEffect(() => {
    if (settings) void currentSite(settings).then(setSite, () => setSite(null));
  }, [settings]);

  /** 끝나면 화면도 바뀌어 있음 (refocus가 바뀐 화면을 봄) */
  const update = async (patch: Partial<Settings>) => {
    const saved = await saveSettings(patch);
    flushSync(() => setSettings(saved));
  };

  /** 새로고침해서 검사한 뒤 상태를 다시 보여 줌. 서버 답까지 기다림 */
  async function reload() {
    if (!site || !settings) return;
    setRecheck(true);
    await browser.tabs.reload(site.tabId).catch(() => undefined);
    let now: CurrentSite | null = site;
    for (let i = 0; i < 24 && now?.kind === 'unchecked'; i++) {
      await new Promise((r) => setTimeout(r, 500));
      now = await currentSite(settings).catch(() => site);
    }
    flushSync(() => {
      setSite(afterReload(now));
      setRecheck(false);
    });
    refocus(() => document.getElementById('message'));
  }

  /** 닫은 경고를 페이지에 다시 띄움. 팝업이 가리지 않게 닫음 */
  async function showWarning() {
    if (!site) return;
    await browser.tabs.sendMessage(site.tabId, { type: 'show-warning' } satisfies Message).catch(() => undefined);
    window.close();
  }

  const siteAction = ((): SiteAction | null => {
    if (!site || !settings) return null;
    if (site.kind === 'off') return { label: '경고 켜기', run: () => update({ autoCheck: true }) };
    if (site.kind === 'unchecked') return { label: '새로고침', run: reload };
    if (site.kind === 'high' || site.kind === 'caution') return { label: '경고 다시 보기', run: showWarning };
    if (site.kind === 'trusted')
      return { label: '다시 경고받기', run: () => update({ allowlist: settings.allowlist.filter((h) => h !== site.host) }) };
    return null;
  })();

  async function clear() {
    await Promise.all([clearHistory(), forgetCheck()]);
    setCleared([...cleared, ...history]);
    setHistory([]);
  }

  async function removeOne(entry: HistoryEntry) {
    // 팝업에 남겨 둔 검사가 이 글일 수 있음
    await Promise.all([removeHistory(entry), (entry.kind === 'text' || entry.kind === 'link') && forgetCheck()]);
    const left = await getHistory();
    flushSync(() => {
      setCleared([...cleared, entry]);
      setHistory(left);
    });
    refocus(() => document.getElementById('undo'));
  }

  async function restore() {
    await restoreHistory(cleared);
    const back = await getHistory();
    flushSync(() => {
      setCleared([]);
      setHistory(back);
    });
    refocus(() => document.getElementById('tab-history'));
  }

  const tone = view !== 'check' ? 'low' : (result ?? (site ? SITE_TONE[site.kind] : 'low'));
  const go = (id: View, label: string) => (
    <button type="button" id={`tab-${id}`} aria-current={view === id ? 'page' : undefined} onClick={() => setView(id)}>
      {label}
    </button>
  );

  return (
    <main>
      {/* 머리는 바로 아래 상태와 한 덩어리로 보이게 같은 색으로 칠함 */}
      <header className={`bar tone ${tone}`}>
        {view !== 'check' ? (
          <button type="button" id="tab-check" className="back" onClick={() => setView('check')}>
            검사
          </button>
        ) : result ? (
          <button type="button" className="back" onClick={() => startOver.current()}>
            새로 검사
          </button>
        ) : (
          <h1>
            <Icon svg={tone === 'high' ? ICONS.danger : ICONS.logo} />
            Scam Shield
          </h1>
        )}
        <nav aria-label="화면">
          {go('history', '기록')}
          {go('settings', '설정')}
        </nav>
      </header>

      {/* 검사 화면은 숨기기만 함: 기록이나 설정에 다녀와도 쓰던 글과 결과가 남음 */}
      <div className="view" id="panel-check" hidden={view !== 'check'}>
        <Check
          site={(compact) => <Site site={site} action={siteAction} busy={recheck} compact={compact} />}
          onResult={setResult}
          startOver={startOver}
          onChecked={() => void getHistory().then(setHistory)}
        />
      </div>
      <div className="view" id="panel-history" hidden={view !== 'history'}>
        <History
          items={history}
          removed={cleared.length}
          onRemove={(h) => void removeOne(h)}
          onClear={() => void clear()}
          onRestore={() => void restore()}
        />
      </div>
      <div className="view" id="panel-settings" hidden={view !== 'settings'}>
        {settings && <SettingsPanel settings={settings} llm={llm} update={update} />}
      </div>
    </main>
  );
}

const SITE_TONE: Record<SiteState['kind'], Tone> = {
  high: 'high',
  caution: 'caution',
  official: 'official',
  trusted: 'low',
  clear: 'low',
  off: 'none',
  unchecked: 'none',
};

/** 한 줄 주소. 자리가 모자라면 마음대로 꾸밀 수 있는 앞부분을 줄이고, 사이트의 진짜 이름은 남김 */
function HostLine({ host }: { host: string }) {
  const [front, name] = splitHost(host);
  return (
    <span className="label host-line" title={host}>
      {front && <span>{front}</span>}
      <span>{name}</span>
    </span>
  );
}

function FullHost({ host }: { host: string }) {
  const [front, name] = splitHost(host);
  return (
    <>
      {front}
      <b>{name}</b>
    </>
  );
}

interface SiteAction {
  label: string;
  run: () => Promise<void>;
}

/** 지금 사이트의 상태. compact: 앞서 검사한 결과를 보여 줄 때 그 아래에 두는 한 줄. 경고한 사이트일 때만 */
function Site({ site, action, busy, compact }: { site: SiteState | null | undefined; action: SiteAction | null; busy: boolean; compact: boolean }) {
  if (!site) {
    if (compact) return null;
    return (
      <section className="site hero tone low" aria-label="지금 사이트">
        <Icon svg={ICONS.logo} />
        <h2>{site === null ? '의심되면 먼저 검사하세요' : '확인하고 있습니다'}</h2>
        <p>{site === null ? '받은 글, 링크, 사진을 봐 드립니다' : '잠시만 기다리세요'}</p>
      </section>
    );
  }
  const { host, kind, title, note } = site;
  const tone = SITE_TONE[kind];
  if (compact && tone !== 'high' && tone !== 'caution') return null;
  const Title = compact ? 'strong' : 'h2';
  return (
    <section className={`site tone ${tone} ${compact ? 'compact' : 'hero'}`} aria-label="지금 사이트">
      <Icon svg={TONE_ICON[tone]} />
      <div>
        <Title>
          {compact && '지금 사이트: '}
          <span role="status">{busy ? '검사 중…' : title}</span>
        </Title>
        <div className="host">
          <HostLine host={host} />
        </div>
        {!compact && <p>{busy ? '잠시만 기다리세요' : note}</p>}
        {!compact && kind === 'clear' && (
          <ReportButton
            key={host}
            label={REPORT_SITE_LABEL}
            message={{ type: 'send-feedback', kind: 'false_negative', target: 'url', input: `https://${host}/` }}
          />
        )}
      </div>
      {action && (
        <button type="button" className={`btn${compact ? ' small' : ''}`} disabled={busy} onClick={() => void action.run()}>
          {action.label}
        </button>
      )}
    </section>
  );
}

function Check({
  site,
  onResult,
  startOver,
  onChecked,
}: {
  site: (compact: boolean) => ReactNode;
  onResult: (tone: Tone | null) => void;
  /** 머리의 '새로 검사'가 부름 */
  startOver: RefObject<() => void>;
  onChecked: () => void;
}) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState<TextCheckOutcome | null>(null);
  /** 링크만 붙여넣었을 때의 결과 */
  const [link, setLink] = useState<LinkOutcome | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  /** 팝업을 닫기 전의 결과를 다시 보여 주는 중 */
  const [restored, setRestored] = useState(false);
  const resultRef = useRef<HTMLElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const length = text.trim().length;
  const canCheck = !busy && length > 0;

  useEffect(() => {
    if (!outcome && !link) return;
    resultRef.current?.focus({ preventScroll: true });
    resultRef.current?.closest('.view')?.scrollTo(0, 0);
  }, [outcome, link]);

  const tone = link ? link.text.tone : outcome ? (isUnchecked(outcome.result) ? 'none' : outcome.result.risk) : null;
  useLayoutEffect(() => {
    onResult(tone);
    startOver.current = () => again('');
  });

  // 팝업을 닫기 전에 쓰던 글이나 결과, 우클릭에서 넘어온 글을 이어서 보여 줌
  // biome-ignore lint/correctness/useExhaustiveDependencies: 처음 열릴 때 한 번만 함
  useEffect(() => {
    void getKeptCheck()
      .catch(() => null)
      .then((kept) => {
        if (kept) {
          setText(kept.text);
          setOutcome(kept.outcome ?? null);
          setLink(kept.link ?? null);
          setRestored(Boolean(kept.outcome ?? kept.link));
          if (kept.run) void check(kept.text);
        }
        setLoaded(true);
      });
  }, []);

  useEffect(() => {
    if (loaded) void keepCheck({ text, outcome, link, run: busy });
  }, [loaded, text, outcome, link, busy]);

  async function check(text: string) {
    setBusy(true);
    setError(null);
    const url = onlyLink(text);
    const ask = <T,>(message: Message): Promise<T | undefined> => browser.runtime.sendMessage(message).catch(() => undefined);
    let reply: CheckLinkReply | CheckTextReply | undefined;
    if (url) {
      reply = await ask<CheckLinkReply>({ type: 'check-link', url, keep: text });
      if (reply?.ok) setLink(reply.data);
    } else {
      reply = await ask<CheckTextReply>({ type: 'check-text', text, keep: true });
      if (reply?.ok) setOutcome(reply.data);
    }
    setBusy(false);
    if (!reply?.ok) {
      setError(reply?.error ?? notChecked('검사 결과를 받지 못했습니다. 다시 시도하세요.', url ? 'link' : 'text'));
      inputRef.current?.focus();
    }
    onChecked();
  }

  /** 캡처를 붙여넣으면 사진 검사 화면으로 넘김 */
  async function openPhotos(photos: File[]) {
    if (await handOffPhotos(photos)) openPage('/file.html');
    else setError('사진이 너무 큽니다. 아래 "사진"을 눌러 골라 주세요.');
  }

  function again(next: string) {
    setText(next);
    setOutcome(null);
    setLink(null);
    setRestored(false);
    setTimeout(() => inputRef.current?.focus());
  }

  if (!loaded) return null;

  // 결과가 나오면 입력칸을 접음: 팝업 높이가 600px로 막혀 있어 결과가 화면 밖으로 밀림
  const asked = (
    <>
      <div className="asked">
        <p title={text}>{titleOf(text)}</p>
        <button type="button" className="textlink" onClick={() => again(text)}>
          고치기
        </button>
      </div>
      {restored && site(true)}
    </>
  );
  if (link) return <LinkCard ref={resultRef} outcome={link} asked={asked} />;
  if (outcome) {
    const r = outcome.result;
    return (
      <VerdictCard
        ref={resultRef}
        asked={asked}
        risk={r.risk}
        score={r.score}
        summary={r.summary}
        unchecked={r.unchecked}
        links={outcome.links}
        cases={r.similar_cases}
        cut={outcome.cut}
        flag={r.reported_identifier ? REPORTED_IDENTIFIER_NOTE : undefined}
        points={r.signals}
        pointStyle="chips"
        actions={r.actions}
        help={helpFor(r)}
      >
          <div className="foot">
            <TextReports outcome={outcome} />
            <p className="note">
              {r.llm_used && `${LLM_NOTE} `}
              {AUTO_NOTE}{' '}
              {r.advisory_url && r.attribution[0] && (
                <a href={r.advisory_url} target="_blank" rel="noopener noreferrer">
                  {r.attribution[0]}
                </a>
              )}
            </p>
          </div>
      </VerdictCard>
    );
  }

  return (
    <>
      {site(false)}
      <section className="ask">
        <label htmlFor="message" className="sr-only">
          의심되는 글이나 링크
        </label>
        <textarea
          ref={inputRef}
          id="message"
          autoFocus
          value={text}
          readOnly={busy} // 검사하는 사이에 고치면 고친 글에 앞 글의 결과가 붙음
          rows={3}
          placeholder="받은 글이나 링크를 여기에 붙여넣으세요"
          aria-describedby={text ? 'message-note' : undefined}
          onChange={(e) => setText(e.target.value)}
          onPaste={(e) => {
            const photos = pastedPhotos(e.clipboardData);
            if (photos.length === 0) return;
            e.preventDefault();
            void openPhotos(photos);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && canCheck) void check(text);
          }}
        />
        {text ? (
          <>
            <button
              type="button"
              className="btn primary wide"
              disabled={!canCheck}
              aria-busy={busy}
              title="Ctrl + Enter"
              onClick={() => void check(text)}
            >
              {busy && <span className="spinner" aria-hidden="true" />}
              {busy ? '검사 중…' : '사기인지 검사'}
            </button>
            {error && <ErrorNote after={Boolean(site)}>{error}</ErrorNote>}
            <p className="note" id="message-note">
              {onlyLink(text) ? '들어가지 않고 주소만 보냅니다' : '전화번호와 계좌번호는 가리고 보냅니다'}
            </p>
            {length > MAX_CHECK && <p className="note">{TOO_LONG_NOTE}</p>}
          </>
        ) : (
          <>
            <div className="kinds" role="group" aria-label="글이 아닌 것 검사">
              {(
                [
                  [ICONS.image, '사진'],
                  [ICONS.mic, '녹음'],
                  [ICONS.file, '파일'],
                ] as const
              ).map(([icon, name]) => (
                <button key={name} type="button" onClick={() => openPage('/file.html')}>
                  <Icon svg={icon} />
                  {name}
                </button>
              ))}
            </div>
            {error && <ErrorNote>{error}</ErrorNote>}
            <p className="note">
              글은 드래그해서, 링크는 누르기 전에 우클릭해도 검사됩니다.{' '}
              <button type="button" className="textlink" onClick={() => again(EXAMPLE)}>
                예시 넣기
              </button>
            </p>
          </>
        )}
      </section>
      <HelpLink row />
    </>
  );
}

function History({
  items,
  removed,
  onRemove,
  onClear,
  onRestore,
}: {
  items: HistoryEntry[];
  /** 이 창에서 지운 개수 */
  removed: number;
  onRemove: (entry: HistoryEntry) => void;
  onClear: () => void;
  onRestore: () => void;
}) {
  const [riskyOnly, setRiskyOnly] = useState(false);
  const risky = items.filter((h) => h.risk !== 'low');
  const canFilter = risky.length > 0 && risky.length < items.length;
  const shown = riskyOnly && canFilter ? risky : items;
  const undoable = removed > 0;
  if (items.length === 0) {
    return (
      <div className="empty">
        <Icon svg={ICONS.clock} />
        <h1 role="status">{undoable ? '기록을 모두 지웠습니다' : '아직 검사한 기록이 없습니다'}</h1>
        <p className="note">
          {undoable
            ? '이 창을 닫기 전까지 되돌릴 수 있습니다.'
            : '검사하면 결과가 여기에 쌓입니다. 이 브라우저에만 저장합니다.'}
        </p>
        {undoable && (
          <button type="button" id="undo" className="btn small" autoFocus onClick={onRestore}>
            되돌리기
          </button>
        )}
      </div>
    );
  }
  return (
    <>
      <div className="title">
        <h1>검사 기록</h1>
        <button type="button" className="textlink" onClick={onClear}>
          모두 지우기
        </button>
      </div>
      {undoable && (
        <div className="undo">
          <span role="status">기록 {removed}개를 지웠습니다</span>
          <button type="button" id="undo" className="btn small" onClick={onRestore}>
            되돌리기
          </button>
        </div>
      )}
      {canFilter && (
        <div className="filter" role="group" aria-label="기록 골라 보기">
          <button type="button" aria-pressed={!riskyOnly} onClick={() => setRiskyOnly(false)}>
            전체 {items.length}
          </button>
          <button type="button" aria-pressed={riskyOnly} onClick={() => setRiskyOnly(true)}>
            조심할 것 {risky.length}
          </button>
        </div>
      )}
      <ul className="history">
        {shown.map((h) => (
          <li key={`${h.at}-${h.label}`} className={`tone ${h.unchecked ? 'none' : h.risk}`}>
            <details onToggle={showOpened}>
              <summary>
                {h.kind === 'url' || h.kind === 'link' ? (
                  <HostLine host={h.label} />
                ) : (
                  <span className="label">{h.kind === 'file' ? shortName(h.label, 26) : h.label}</span>
                )}
                <span className="sub">
                  <b>{shortLabel(h)}</b> · {KINDS[h.kind]} · <span className="when">{timeAgo(h.at)}</span>
                  {h.times && ` · ${h.times}번`}
                </span>
              </summary>
              <div className="detail">
                {/* 위 줄에서 잘렸을 만한 길이만 다시 보여 줌 */}
                {h.label.length > 18 && <p className="full">{h.kind === 'url' || h.kind === 'link' ? <FullHost host={h.label} /> : h.label}</p>}
                {h.summary && <p>{glue(h.summary)}</p>}
                {h.actions && h.actions.length > 0 && (
                  <>
                    <h2>{actionsHeading(h.risk, h.unchecked)}</h2>
                    <ol className="points">
                      {h.actions.map((a) => (
                        <li key={a}>{a}</li>
                      ))}
                    </ol>
                  </>
                )}
                {h.reasons && h.reasons.length > 0 && (
                  <>
                    <h2>{pointsHeading(h.risk)}</h2>
                    <ul className="points">
                      {h.reasons.map((r) => (
                        <li key={r}>{r}</li>
                      ))}
                    </ul>
                  </>
                )}
                {h.risk !== 'low' && (
                  <p>
                    <HelpLink situation={h.help ?? HELP_BY_KIND[h.kind]} />
                  </p>
                )}
                <div className="meta note">
                  <span>
                    {/* 링크 결과 화면에도 점수는 없음 */}
                    {showsScore(h.risk) && h.kind !== 'link' && <span>위험 점수 {h.score}/100</span>}
                    <time dateTime={new Date(h.at).toISOString()}>
                      {new Date(h.at).toLocaleString('ko-KR', { dateStyle: 'medium', timeStyle: 'short' })}
                    </time>
                  </span>
                  <button type="button" className="textlink" onClick={() => onRemove(h)}>
                    이 기록 지우기
                  </button>
                </div>
              </div>
            </details>
          </li>
        ))}
      </ul>
      <p className="note end">이 브라우저에만 저장합니다. 주소는 사이트 이름만 남깁니다.</p>
    </>
  );
}

function SettingsPanel({
  settings,
  llm,
  update,
}: {
  settings: Settings;
  llm: LlmProvider | null;
  update: (patch: Partial<Settings>) => Promise<void>;
}) {
  const trusted = useRef<HTMLUListElement>(null);

  async function distrust(host: string) {
    const i = settings.allowlist.indexOf(host);
    await update({ allowlist: settings.allowlist.filter((h) => h !== host) });
    refocus(() => {
      const left = trusted.current?.querySelectorAll('button') ?? [];
      return left[Math.min(i, left.length - 1)] ?? document.getElementById('tab-settings');
    });
  }

  return (
    <>
      <div className="title">
        <h1>설정</h1>
      </div>
      <section className="list">
        <Switch
          checked={settings.autoCheck}
          hint="들어가면 바로 알려 줍니다"
          onChange={() => void update({ autoCheck: !settings.autoCheck })}
        >
          위험한 사이트 경고
        </Switch>
        {settings.autoCheck && (
          <Switch
            checked={settings.pageCheck}
            hint="화면 모양을 이 브라우저 안에서만 봅니다"
            onChange={() => void update({ pageCheck: !settings.pageCheck })}
          >
            가짜 로그인 화면 찾기
          </Switch>
        )}
        <Switch
          checked={settings.largeText}
          hint="결과와 경고를 더 크게 보여 줍니다"
          onChange={() => void update({ largeText: !settings.largeText })}
        >
          큰 글씨
        </Switch>
        <Switch
          checked={settings.tradeButton}
          hint="번개장터·중고나라·당근 글에 띄웁니다"
          onChange={() => void update({ tradeButton: !settings.tradeButton })}
        >
          중고거래 검사 버튼
        </Switch>
      </section>

      {settings.allowlist.length > 0 && (
        <section className="list trusted">
          <h2>믿기로 한 사이트</h2>
          <p className="note">위험해도 경고하지 않습니다.</p>
          <ul ref={trusted}>
            {settings.allowlist.map((host) => (
              <li key={host} className="setting-row">
                <HostLine host={host} />
                <button
                  type="button"
                  className="btn small"
                  aria-label={`${host} 해제`}
                  onClick={() => void distrust(host)}
                >
                  해제
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="more">
        <button type="button" className="rowlink" onClick={() => void browser.runtime.openOptionsPage()}>
          내 AI 키 연결 <small>{llm ? PROVIDERS[llm].name : '안 됨'}</small>
        </button>
        <button type="button" className="rowlink" onClick={() => openPage('/welcome.html#guide')}>
          사용법과 보내는 정보
        </button>
      </div>
      {/* Google 세이프 브라우징 이용 조건: 보호가 완전하지 않다고 알림 */}
      <p className="note end">위험 사이트 목록과 Google 세이프 브라우징을 씁니다. {AUTO_NOTE}</p>
    </>
  );
}

import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { browser } from 'wxt/browser';
import { splitHost } from '@/lib/domain';
import { ErrorNote, HelpLink, Icon, LinkCard, ReportButton, Switch, TextReports, VerdictCard } from '@/components/ui';
import { actionsHeading, AUTO_NOTE, LLM_NOTE, pointsHeading, REPORT_SITE_LABEL, REPORTED_IDENTIFIER_NOTE, RISK_LABEL, showsScore, timeAgo, UNCHECKED_LABEL } from '@/lib/copy';
import { clearHistory, getHistory, type HistoryEntry, removeHistory, restoreHistory, shortName, titleOf } from '@/lib/history';
import { ICONS } from '@/lib/icons';
import { forgetCheck, getKeptCheck, keepCheck } from '@/lib/kept';
import { type LinkOutcome, onlyLink } from '@/lib/link';
import { getLlmConfig, type LlmProvider, PROVIDERS } from '@/lib/llm';
import { helpFor } from '@/lib/help';
import { MAX_CHECK, TOO_LONG_NOTE } from '@/lib/mask';
import type { CheckLinkReply, CheckTextReply, Message, TextCheckOutcome } from '@/lib/messages';
import { handOffPhotos, pastedPhotos } from '@/lib/photos';
import { type CurrentSite, currentSite, type SiteState } from '@/lib/site';
import { getSettings, saveSettings, type Settings } from '@/lib/settings';

const TABS = { check: '검사', history: '기록', settings: '설정' } as const;
const KINDS = {
  url: { icon: ICONS.globe, name: '사이트' },
  link: { icon: ICONS.link, name: '링크' },
  text: { icon: ICONS.text, name: '글' },
  file: { icon: ICONS.file, name: '파일' },
} as const;
const HELP_BY_KIND = { url: 'info', link: 'info', text: 'money', file: 'app' } as const;
const EXAMPLE = '엄마 나 폰 고장나서 친구 폰으로 연락해. 급하게 100만 원만 이 계좌로 보내줘';
type Tab = keyof typeof TABS;
const TAB_IDS = Object.keys(TABS) as Tab[];

const openPage = (path: '/file.html' | '/welcome.html#guide') =>
  void browser.tabs.create({ url: browser.runtime.getURL(path) });

/** 누른 버튼이 사라지면 초점도 사라져 키보드로는 처음부터 다시 찾아가야 함. 가까운 곳으로 옮김 */
const refocus = (find: () => HTMLElement | null | undefined) => {
  if (document.activeElement === document.body) find()?.focus();
};

export default function App() {
  const [tab, setTab] = useState<Tab>('check');
  const [settings, setSettings] = useState<Settings | null>(null);
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [cleared, setCleared] = useState<HistoryEntry[]>([]);
  const [site, setSite] = useState<CurrentSite | null>(null);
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
      setSite(now);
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
    if (site.kind === 'off') return { label: '켜기', run: () => update({ autoCheck: true }) };
    if (site.kind === 'unchecked') return { label: '새로고침', run: reload };
    if (site.kind === 'high' || site.kind === 'caution') return { label: '이유 보기', run: showWarning };
    if (site.kind === 'trusted')
      return { label: '해제', run: () => update({ allowlist: settings.allowlist.filter((h) => h !== site.host) }) };
    return null;
  })();
  const siteRow = site && <Site {...site} action={siteAction} busy={recheck} />;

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

  // 탭은 화살표 키로 옮김 (WAI-ARIA 탭 방식)
  function onTabKey(e: KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const next = TAB_IDS[(TAB_IDS.indexOf(tab) + step + TAB_IDS.length) % TAB_IDS.length]!;
    setTab(next);
    document.getElementById(`tab-${next}`)?.focus();
  }

  return (
    <main>
      <header className="top">
        <img src="/icon/48.png" alt="" width={28} height={28} />
        <h1>Scam Shield</h1>
        {settings && (
          <button
            type="button"
            className={`status ${settings.autoCheck ? 'on' : 'off'}`}
            title="설정 열기"
            onClick={() => setTab('settings')}
          >
            {settings.autoCheck ? '사이트 보호 중' : '사이트 보호 꺼짐'}
          </button>
        )}
      </header>

      <div className="tabs" role="tablist" aria-label="화면" onKeyDown={onTabKey}>
        {TAB_IDS.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`tab-${id}`}
            aria-controls={`panel-${id}`}
            aria-selected={tab === id}
            tabIndex={tab === id ? 0 : -1}
            onClick={() => setTab(id)}
          >
            {TABS[id]}
          </button>
        ))}
      </div>

      {/* 검사 탭은 숨기기만 함: 다른 탭에 다녀와도 쓰던 글과 결과가 남음 */}
      <div role="tabpanel" id="panel-check" aria-labelledby="tab-check" hidden={tab !== 'check'}>
        <Check site={siteRow} onChecked={() => void getHistory().then(setHistory)} />
      </div>
      <div role="tabpanel" id="panel-history" aria-labelledby="tab-history" hidden={tab !== 'history'}>
        <History
          items={history}
          removed={cleared.length}
          onRemove={(h) => void removeOne(h)}
          onClear={() => void clear()}
          onRestore={() => void restore()}
        />
      </div>
      <div role="tabpanel" id="panel-settings" aria-labelledby="tab-settings" hidden={tab !== 'settings'}>
        {settings && <SettingsPanel settings={settings} llm={llm} update={update} />}
      </div>
    </main>
  );
}

const SITE_ICON: Record<SiteState['kind'], string> = {
  high: ICONS.alert,
  caution: ICONS.caution,
  official: ICONS.ok,
  trusted: ICONS.ok,
  clear: ICONS.globe,
  off: ICONS.globe,
  unchecked: ICONS.globe,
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

function Site({ host, kind, title, note, action, busy }: SiteState & { action: SiteAction | null; busy: boolean }) {
  const tone = kind === 'high' || kind === 'caution' ? kind : kind === 'official' ? 'low' : 'none';
  return (
    <section className={`box site tone ${tone}`} aria-label="지금 사이트">
      <Icon svg={SITE_ICON[kind]} />
      <div>
        <div className="host">
          <HostLine host={host} />
        </div>
        <strong role="status">{busy ? '검사 중…' : title}</strong>
        <div className="more">
          <small>{busy ? '잠시만 기다리세요' : note}</small>
          {kind === 'clear' && (
            <ReportButton
              key={host}
              label={REPORT_SITE_LABEL}
              message={{ type: 'send-feedback', kind: 'false_negative', target: 'url', input: `https://${host}/` }}
            />
          )}
        </div>
      </div>
      {action && (
        <button type="button" className="btn small" disabled={busy} onClick={() => void action.run()}>
          {action.label}
        </button>
      )}
    </section>
  );
}

function Check({ site, onChecked }: { site: ReactNode; onChecked: () => void }) {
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
    resultRef.current?.closest('[role=tabpanel]')?.scrollTo(0, 0);
  }, [outcome, link]);

  // 팝업을 닫기 전에 쓰던 글이나 결과, 우클릭에서 넘어온 글을 이어서 보여 줌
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
      setError(reply?.error ?? '검사 결과를 받지 못했습니다. 다시 시도하세요.');
      inputRef.current?.focus();
    }
    onChecked();
  }

  /** 캡처를 붙여넣으면 사진 검사 화면으로 넘김 */
  async function openPhotos(photos: File[]) {
    if (await handOffPhotos(photos)) openPage('/file.html');
    else setError('사진이 너무 큽니다. 아래 "사진·녹음·파일 검사"에서 골라 주세요.');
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
      {restored && site}
      <div className="asked">
        <p title={text}>{titleOf(text)}</p>
        <button type="button" className="btn small" onClick={() => again(text)}>
          고치기
        </button>
        <button type="button" className="btn small" onClick={() => again('')}>
          새 검사
        </button>
      </div>
    </>
  );
  if (link)
    return (
      <>
        {asked}
        <LinkCard ref={resultRef} outcome={link} />
      </>
    );
  if (outcome) {
    const r = outcome.result;
    return (
      <>
        {asked}
        <VerdictCard
          ref={resultRef}
          risk={r.risk}
          score={r.score}
          summary={r.summary}
          unchecked={r.unchecked}
          links={outcome.links}
          flag={r.reported_identifier ? REPORTED_IDENTIFIER_NOTE : undefined}
          points={r.signals}
          pointStyle="chips"
          actions={r.actions}
          help={helpFor(r)}
        >
          {r.similar_cases.length > 0 && (
            <div>
              <h3>비슷한 실제 사례</h3>
              <ul className="cases">
                {r.similar_cases.map((c) => (
                  <li key={c.url}>
                    <a href={c.url} target="_blank" rel="noopener noreferrer">
                      {c.title}
                    </a>
                    <p className="excerpt">"{c.excerpt}"</p>
                    <p className="note">출처: {c.source}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="foot">
            <TextReports outcome={outcome} />
            {outcome.llmError && <p className="note">내 AI 키로 판단하지 못했습니다: {outcome.llmError}</p>}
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
      </>
    );
  }

  return (
    <>
      {site}
      <section className="box ask">
        <div className="meta">
          <label htmlFor="message">의심되는 글·링크·캡처를 붙여넣으세요</label>
          {text === '' && (
            <button type="button" className="textlink brand" onClick={() => again(EXAMPLE)}>
              예시 넣기
            </button>
          )}
        </div>
        <textarea
          ref={inputRef}
          id="message"
          autoFocus
          value={text}
          readOnly={busy} // 검사하는 사이에 고치면 고친 글에 앞 글의 결과가 붙음
          rows={4}
          placeholder="예: 엄마 나 폰 고장나서 이 번호로 연락해"
          aria-describedby="message-note"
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
        <div className="meta note">
          <span id="message-note">{onlyLink(text) ? '들어가지 않고 주소만 보냅니다' : '전화·계좌번호는 가리고 보냅니다'}</span>
          <span className={length > MAX_CHECK ? 'over' : undefined}>
            {length.toLocaleString()}/{MAX_CHECK.toLocaleString()}
          </span>
        </div>
        {length > MAX_CHECK && <p className="note">{TOO_LONG_NOTE}</p>}
        <button
          type="button"
          className="btn primary wide"
          disabled={!canCheck}
          aria-busy={busy}
          title="Ctrl + Enter"
          onClick={() => void check(text)}
        >
          {busy && <span className="spinner" aria-hidden="true" />}
          {busy ? '검사 중…' : '사기 의심 검사'}
        </button>
        {error && <ErrorNote after={Boolean(site)}>{error}</ErrorNote>}
      </section>

      <button type="button" className="box open-file" onClick={() => openPage('/file.html')}>
        <Icon svg={ICONS.image} />
        <span>
          사진·녹음·파일 검사
          <small>캡처, QR 코드, 통화 녹음, 앱 설치 파일</small>
        </span>
        <span aria-hidden="true">›</span>
      </button>

      {/* 급한 사람이 찾는 것이라 설명보다 위에 둠: 사이트 줄이 있으면 맨 아래는 화면 밖임 */}
      <HelpLink />
      {/* Google 세이프 브라우징 이용 조건: 보호가 완전하지 않다고 알림 */}
      <p className="note tip">
        웹페이지의 글은 드래그해서, 링크는 누르기 전에 우클릭해 검사할 수 있습니다. 위험 사이트 목록과 Google 세이프 브라우징을 쓰지만,{' '}
        {AUTO_NOTE}
      </p>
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
        <p role="status">
          <strong>{undoable ? '기록을 모두 지웠습니다' : '아직 검사한 기록이 없습니다'}</strong>
        </p>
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
            주의 이상 {risky.length}
          </button>
        </div>
      )}
      <ul className="box history">
        {shown.map((h) => (
          <li key={`${h.at}-${h.label}`} className={`tone ${h.unchecked ? 'none' : h.risk}`}>
            <details>
              <summary>
                <Icon svg={KINDS[h.kind].icon} />
                {h.kind === 'url' || h.kind === 'link' ? (
                  <HostLine host={h.label} />
                ) : (
                  <span className="label">{h.kind === 'file' ? shortName(h.label, 26) : h.label}</span>
                )}
                <span className="sub">
                  <b>{h.title ?? (h.unchecked ? UNCHECKED_LABEL : RISK_LABEL[h.risk])}</b> · {KINDS[h.kind].name} · <span className="when">{timeAgo(h.at)}</span>
                  {h.times && ` · ${h.times}번`}
                </span>
              </summary>
              <div className="detail">
                {/* 위 줄에서 잘렸을 만한 길이만 다시 보여 줌 */}
                {h.label.length > 18 && <p className="full">{h.kind === 'url' || h.kind === 'link' ? <FullHost host={h.label} /> : h.label}</p>}
                {h.summary && <p>{h.summary}</p>}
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
      <div className="meta">
        <span className="note">이 브라우저에만 저장합니다. 주소는 사이트 이름만 남깁니다.</span>
        <button type="button" className="btn small" onClick={onClear}>
          모두 지우기
        </button>
      </div>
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
      <section className="box list">
        <Switch
          checked={settings.autoCheck}
          hint="위험해 보이는 사이트에 들어가면 경고합니다"
          onChange={() => void update({ autoCheck: !settings.autoCheck })}
        >
          사이트 자동 검사
        </Switch>
        {settings.autoCheck && (
          <Switch
            checked={settings.pageCheck}
            hint="로그인 화면의 모양을 이 브라우저 안에서만 봅니다"
            onChange={() => void update({ pageCheck: !settings.pageCheck })}
          >
            가짜 로그인 화면 찾기
          </Switch>
        )}
        <Switch
          checked={settings.largeText}
          hint="경고창과 검사 결과를 크게 보여 줍니다"
          onChange={() => void update({ largeText: !settings.largeText })}
        >
          큰 글씨
        </Switch>
        <Switch
          checked={settings.tradeButton}
          hint="번개장터·중고나라·당근 글에 보여 줍니다"
          onChange={() => void update({ tradeButton: !settings.tradeButton })}
        >
          "이 거래 검사" 버튼
        </Switch>
        <div className="setting-row">
          <span>
            AI 정밀 판정
            <small>{llm ? `연결됨 · ${PROVIDERS[llm].name}` : '내 AI 키를 연결하면 켜집니다'}</small>
          </span>
          <button type="button" className="btn small" onClick={() => void browser.runtime.openOptionsPage()}>
            {llm ? '바꾸기' : '연결하기'}
          </button>
        </div>
      </section>

      {settings.allowlist.length > 0 && (
        <section className="box list">
          <h2>믿기로 한 사이트</h2>
          <p className="note">자동 검사하지 않습니다.</p>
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

      <button type="button" className="textlink brand" onClick={() => openPage('/welcome.html#guide')}>
        사용법과 서버로 보내는 정보 보기
      </button>
    </>
  );
}

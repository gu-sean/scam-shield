/** 확장 화면(팝업, 안내, 설정, 파일 검사)이 함께 쓰는 부품. 모양은 assets/ui.css */
import { Fragment, type ReactNode, type Ref, useState } from 'react';
import { browser } from 'wxt/browser';
import type { Risk, SimilarCase } from '@/lib/api';
import {
  actionsHeading,
  AUTO_NOTE,
  COPIED,
  COPY_FAILED,
  CUT_NOTE,
  COPY_LABEL,
  FEEDBACK_LABEL,
  isUnchecked,
  LINK_FEEDBACK_LABEL,
  llmFailed,
  openReal,
  pointsHeading,
  REPORT_IDENTIFIER_LABEL,
  REPORT_IDENTIFIER_NOTE,
  reportStatus,
  resultText,
  RISK_LABEL,
  scoreLabel,
  showsScore,
  splitAction,
  glue,
  type Tone,
  UNCHECKED_LABEL,
  uncheckedSummary,
} from '@/lib/text/copy';
import { shownHost } from '@/lib/site/domain';
import { helpLabel, helpPath, type Situation } from '@/lib/text/help';
import { hostOf } from '@/lib/history';
import { ICONS, TONE_ICON } from '@/lib/view/icons';
import { LINK_KIND, linkCopyText, type LinkOutcome, MAX_TEXT_LINKS, type TextLink } from '@/lib/site/link';
import type { Message, ReportReply, TextCheckOutcome } from '@/lib/messages';

/** lib/icons.ts의 고정 문자열만 넣음 */
export function Icon({ svg }: { svg: string }) {
  // biome-ignore lint/security/noDangerouslySetInnerHtml: 확장에 들어 있는 고정 그림만 넣음
  return <span className="icon" aria-hidden="true" dangerouslySetInnerHTML={{ __html: svg }} />;
}

/** 오류 안내. 위험 판정으로 읽히지 않게 위험도 색을 쓰지 않음 */
/** after: 위쪽에 늦게 나타나 오류를 밀어내는 것이 있으면, 나타났는지 여부 */
export function ErrorNote({ id, after, children }: { id?: string; after?: boolean; children: ReactNode }) {
  const ref = useRef<HTMLParagraphElement>(null);
  // 큰 글씨에서는 오류의 둘째 줄이 화면 아래로 밀림. 중괄호가 있어야 함: 새 크롬의 scrollIntoView는 Promise를 돌려주고, 리액트는 그것을 정리 함수로 불러 화면이 통째로 사라짐
  useEffect(() => {
    void ref.current?.scrollIntoView({ block: 'nearest' });
  }, [children, after]);
  return (
    <p id={id} ref={ref} className="alert error" role="alert">
      <Icon svg={ICONS.caution} />
      <span>{children}</span>
    </p>
  );
}

export function Switch({
  checked,
  onChange,
  hint,
  children,
}: {
  checked: boolean;
  onChange: () => void;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="switch">
      <span>
        {children}
        {hint && <small>{hint}</small>}
      </span>
      <input type="checkbox" role="switch" checked={checked} onChange={onChange} />
    </label>
  );
}

/** 결과 문구로 바뀌는 신고 버튼. 보내지 못했으면 다시 누를 수 있음 */
export function ReportButton({ label, message }: { label: string; message: Message }) {
  const [status, setStatus] = useState<string | null>(null);
  const [locked, setLocked] = useState(false);
  async function send() {
    setLocked(true);
    setStatus('보내는 중…');
    const reply: ReportReply | undefined = await browser.runtime.sendMessage(message).catch(() => undefined);
    setStatus(reportStatus(reply));
    setLocked(reply?.ok === true);
  }
  return (
    <button type="button" className="textlink" disabled={locked} onClick={send}>
      <span aria-live="polite">{status ?? label}</span>
    </button>
  );
}

/** 결과를 가족·지인에게 알릴 수 있게 글로 복사함 */
export function CopyResult({ text }: { text: string }) {
  const [status, setStatus] = useState(COPY_LABEL);
  const copy = () =>
    navigator.clipboard.writeText(text).then(
      () => setStatus(COPIED),
      () => setStatus(COPY_FAILED),
    );
  return (
    <button type="button" className="textlink" onClick={() => void copy()}>
      <span aria-live="polite">{status}</span>
    </button>
  );
}

/** 글 검사 결과 아래의 '판정 틀림'·'번호 신고' */
export function TextReports({ outcome }: { outcome: TextCheckOutcome }) {
  const kind = outcome.result.risk === 'low' ? 'false_negative' : 'false_positive';
  return (
    <div key={outcome.masked}>
      <div className="links">
        <CopyResult text={resultText(outcome.result)} />
        <ReportButton
          label={FEEDBACK_LABEL[kind]}
          message={{ type: 'send-feedback', kind, target: 'text', input: outcome.masked }}
        />
        {outcome.identifiers.length > 0 && (
          <ReportButton
            label={REPORT_IDENTIFIER_LABEL}
            message={{ type: 'report-identifiers', identifiers: outcome.identifiers }}
          />
        )}
      </div>
      {outcome.identifiers.length > 0 && <p className="note">{REPORT_IDENTIFIER_NOTE}</p>}
      {outcome.llmError && <p className="note">{llmFailed(outcome.llmError)}</p>}
    </div>
  );
}

/** 피해 대처 화면을 새 탭에서 열기. row: 결과와 첫 화면의 한 줄 */
export function HelpLink({ situation = 'money', row }: { situation?: Situation; row?: boolean }) {
  return (
    <button
      type="button"
      className={row ? 'rowlink' : 'textlink brand'}
      onClick={() => void browser.tabs.create({ url: browser.runtime.getURL(helpPath(situation)) })}
    >
      {helpLabel(situation)}
    </button>
  );
}

function Action({ text }: { text: string }) {
  const { lead, rest } = splitAction(text);
  return (
    <li>
      {glue(lead)}
      {rest && <p>{glue(rest)}</p>}
    </li>
  );
}

/** 판정 머리. 페이지 위 창(lib/view/ui.ts mount)과 같은 구조 */
function Head({ tone, name, title, summary }: { tone: Tone; name?: string; title: string; summary?: string }) {
  return (
    <div className="head">
      {name && <p className="card-title">{name}</p>}
      <div className="verdict">
        <Icon svg={TONE_ICON[tone]} />
        <h2>{title}</h2>
      </div>
      {summary && <p className="summary">{glue(summary)}</p>}
    </div>
  );
}

export interface VerdictProps {
  risk: Risk;
  score: number;
  /** 여러 결과를 함께 보여 줄 때 무엇의 결과인지 */
  title?: string;
  /** 판정 문구를 따로 정할 때 (파일) */
  label?: string;
  summary?: string;
  /** 서버가 판단하지 못했다고 알린 글 */
  unchecked?: boolean;
  flag?: string;
  /** 긴 글이라 가운데는 검사하지 못했는지 */
  cut?: boolean;
  /** 짧은 꼬리표(chips) 또는 문장(list) */
  points: string[];
  pointStyle: 'chips' | 'list';
  actions: string[];
  /** 글 속 링크가 실제로 가는 곳 */
  links?: TextLink[];
  cases?: SimilarCase[];
  /** '이미 보냈어요'에서 먼저 보여 줄 상황 */
  help?: Situation;
  /** 판정 바로 아래: 검사한 글 */
  asked?: ReactNode;
  /** 신고 버튼, 출처, 주의 문구 */
  children?: ReactNode;
  ref?: Ref<HTMLElement>;
}

/** 펼친 내용이 화면 아래에 숨으면 눌러도 아무 일 없는 것처럼 보이므로 따라 내려감 */
export const showOpened = ({ currentTarget: details }: { currentTarget: HTMLDetailsElement }) => {
  if (details.open) void details.scrollIntoView({ block: 'nearest' });
};

/** 판정 → 할 일 → 이유 순서. 페이지 위 결과 창(lib/view/ui.ts)과 같은 구조 */
export function VerdictCard({ risk, score, title, label, summary, unchecked: told, flag, cut, points, pointStyle, actions, links = [], cases = [], help, asked, children, ref }: VerdictProps) {
  const unchecked = isUnchecked({ risk, summary: summary ?? '', unchecked: told });
  const tone = unchecked ? 'none' : risk;
  const verdict = unchecked ? UNCHECKED_LABEL : (label ?? RISK_LABEL[risk]);
  return (
    <section ref={ref} className={`result tone ${tone}`} tabIndex={-1} aria-label={`검사 결과: ${verdict}`}>
      <Head tone={tone} name={title} title={verdict} summary={summary && (unchecked ? uncheckedSummary(summary) : summary)} />
      {asked}
      <div className="body">
        {cut && <p className="note">{glue(CUT_NOTE)}</p>}
        {flag && <p className="flag">{flag}</p>}
        {actions.length > 0 && (
          <div className="todo">
            <h3>{actionsHeading(risk, unchecked)}</h3>
            <ol>
              {actions.map((a) => (
                <Action key={a} text={a} />
              ))}
            </ol>
          </div>
        )}
        {links.length > 0 && <TextLinks links={links} />}
        {(showsScore(risk) || points.length > 0 || cases.length > 0) && (
          <details className="why" onToggle={showOpened}>
            <summary>{pointsHeading(risk)}</summary>
            <div>
              {points.length > 0 && (
                <ul className={pointStyle === 'chips' ? 'chips' : 'points'}>
                  {points.map((p) => (
                    <li key={p}>{glue(p)}</li>
                  ))}
                </ul>
              )}
              {showsScore(risk) && (
                <div>
                  <p className="score">
                    위험 점수 <b>{score}</b>/100
                  </p>
                  <div className="meter" role="img" aria-label={scoreLabel(score)}>
                    <span style={{ width: `${score}%` }} />
                  </div>
                </div>
              )}
              {cases.length > 0 && (
                <div>
                  <h3>비슷한 실제 사례</h3>
                  <ul className="cases">
                    {cases.map((c) => (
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
            </div>
          </details>
        )}
        {risk !== 'low' || unchecked ? <HelpLink row situation={help} /> : null}
        {children}
      </div>
    </section>
  );
}

/** 점 뒤에서만 줄을 바꿈 (lib/view/ui.ts breakable) */
const breakable = (host: string) =>
  host.split(/(?<=\.)/).map((part, i) => (
    <Fragment key={i}>
      {part}
      <wbr />
    </Fragment>
  ));

/** 글 속 링크가 실제로 가는 곳. 앞부분은 꾸밀 수 있으므로 사이트의 진짜 이름만 굵게 */
function TextLinks({ links }: { links: TextLink[] }) {
  return (
    <div>
      <h3>글 속 링크가 가는 곳</h3>
      <dl className="hosts">
        {links.slice(0, MAX_TEXT_LINKS).map(({ host, kind, note }) => {
          const [front, name] = shownHost(host);
          return (
            <Fragment key={host}>
              <dt>{LINK_KIND[kind]}</dt>
              <dd>
                {breakable(front)}
                <b className={kind === 'fake' ? 'now' : undefined}>{breakable(name)}</b>
              </dd>
              {note && <dd className="tip">{glue(note)}</dd>}
            </Fragment>
          );
        })}
        {links.length > MAX_TEXT_LINKS && <dd className="tip">그 밖에 {links.length - MAX_TEXT_LINKS}곳</dd>}
      </dl>
    </div>
  );
}

/** 링크 검사 결과. 페이지 위 창(lib/view/ui.ts showLinkResult)과 같은 구조 */
export function LinkCard({ outcome, title, asked, ref }: { outcome: LinkOutcome; title?: string; asked?: ReactNode; ref?: Ref<HTMLElement> }) {
  const { url, text, result: r } = outcome;
  const { hostname, port } = new URL(url);
  const [front, name] = shownHost(hostname);
  const kind = r.risk === 'low' ? 'false_negative' : 'false_positive';
  return (
    <section ref={ref} className={`result tone ${text.tone}`} tabIndex={-1} aria-label={`검사 결과: ${text.title}`}>
      <Head tone={text.tone} name={title} title={text.title} summary={text.summary} />
      {asked}
      <div className="body">
        <dl className="hosts">
          <dt>가는 주소</dt>
          <dd>
            {breakable(front)}
            <b className="now">{breakable(name + (port && `:${port}`))}</b>
          </dd>
          {r.official_url && (
            <>
              <dt>공식 주소</dt>
              <dd>{hostOf(r.official_url)}</dd>
            </>
          )}
          {front && front !== 'www.' && (
            <dd className="tip">굵은 글자가 이 링크의 진짜 이름입니다. 앞부분은 누구나 꾸밀 수 있습니다.</dd>
          )}
        </dl>
        {r.official_url && (
          <a className="btn primary" href={r.official_url} target="_blank" rel="noopener noreferrer">
            {openReal(outcome.brand)}
          </a>
        )}
        {r.reasons.length > 0 && (
          <details className="why" onToggle={showOpened}>
            <summary>{pointsHeading(r.risk)}</summary>
            <div>
              <ul className="points">
                {r.reasons.map((x) => (
                  <li key={x.code}>{glue(x.message)}</li>
                ))}
              </ul>
            </div>
          </details>
        )}
        {r.risk !== 'low' && <HelpLink row situation="info" />}
        <div className="foot">
          <div className="links">
            <CopyResult text={linkCopyText(outcome)} />
            <ReportButton label={LINK_FEEDBACK_LABEL[kind]} message={{ type: 'send-feedback', kind, target: 'url', input: url }} />
          </div>
          <p className="note">
            {AUTO_NOTE}{' '}
            {r.advisory_url && r.attribution[0] && (
              <a href={r.advisory_url} target="_blank" rel="noopener noreferrer">
                {r.attribution[0]}
              </a>
            )}{' '}
            {r.learn_more_url && (
              <a href={r.learn_more_url} target="_blank" rel="noopener noreferrer">
                이 위험 더 알아보기
              </a>
            )}
          </p>
        </div>
      </div>
    </section>
  );
}

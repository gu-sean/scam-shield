/** 확장 화면(팝업, 안내, 설정, 파일 검사)이 함께 쓰는 부품. 모양은 assets/ui.css */
import { Fragment, type ReactNode, type Ref, useState } from 'react';
import { browser } from 'wxt/browser';
import type { Risk } from '@/lib/api';
import {
  actionsHeading,
  AUTO_NOTE,
  COPIED,
  COPY_FAILED,
  COPY_LABEL,
  FEEDBACK_LABEL,
  isUnchecked,
  LINK_FEEDBACK_LABEL,
  pointsHeading,
  REPORT_IDENTIFIER_LABEL,
  REPORT_IDENTIFIER_NOTE,
  reportStatus,
  resultText,
  RISK_LABEL,
  scoreLabel,
  showsScore,
  UNCHECKED_LABEL,
  uncheckedSummary,
} from '@/lib/copy';
import { shownHost } from '@/lib/domain';
import { HELP_LABEL, helpPath, type Situation } from '@/lib/help';
import { hostOf } from '@/lib/history';
import { ICONS, RISK_ICON } from '@/lib/icons';
import { LINK_KIND, linkCopyText, type LinkOutcome, MAX_TEXT_LINKS, type TextLink } from '@/lib/link';
import type { Message, ReportReply, TextCheckOutcome } from '@/lib/messages';

/** lib/icons.ts의 고정 문자열만 넣음 */
export function Icon({ svg }: { svg: string }) {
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
    </div>
  );
}

/** 피해 대처 화면을 새 탭에서 열기 */
export function HelpLink({ situation = 'money' }: { situation?: Situation }) {
  return (
    <button
      type="button"
      className="textlink brand"
      onClick={() => void browser.tabs.create({ url: browser.runtime.getURL(helpPath(situation)) })}
    >
      {HELP_LABEL}
    </button>
  );
}

export interface VerdictProps {
  risk: Risk;
  score: number;
  title?: string;
  summary?: string;
  /** 서버가 판단하지 못했다고 알린 글 */
  unchecked?: boolean;
  flag?: string;
  /** 짧은 꼬리표(chips) 또는 문장(list) */
  points: string[];
  pointStyle: 'chips' | 'list';
  actions: string[];
  /** 글 속 링크가 실제로 가는 곳 */
  links?: TextLink[];
  /** '이미 피해를 봤다면'에서 먼저 보여 줄 상황 */
  help?: Situation;
  /** 신고 버튼, 출처, 주의 문구 */
  children?: ReactNode;
  ref?: Ref<HTMLElement>;
}

/** 판정 → 할 일 → 이유 순서. 페이지 위 결과 창(lib/ui.ts)과 같은 구조 */
export function VerdictCard({ risk, score, title, summary, unchecked: told, flag, points, pointStyle, actions, links = [], help, children, ref }: VerdictProps) {
  const unchecked = isUnchecked({ risk, summary: summary ?? '', unchecked: told });
  const label = unchecked ? UNCHECKED_LABEL : RISK_LABEL[risk];
  return (
    <section ref={ref} className={`result tone ${unchecked ? 'none' : risk}`} tabIndex={-1} aria-label={`검사 결과: ${label}`}>
      <div className="head">
        {title && <p className="card-title">{title}</p>}
        <div className="verdict">
          <Icon svg={unchecked ? ICONS.caution : RISK_ICON[risk]} />
          <h2>{label}</h2>
          {showsScore(risk) && (
            <span className="score">
              위험 점수 <b>{score}</b>/100
            </span>
          )}
        </div>
        {showsScore(risk) && (
          <div className="meter" role="img" aria-label={scoreLabel(score)}>
            <span style={{ width: `${score}%` }} />
          </div>
        )}
      </div>
      <div className="body">
        {summary && <p className="summary">{unchecked ? uncheckedSummary(summary) : summary}</p>}
        {flag && <p className="flag">{flag}</p>}
        {actions.length > 0 && (
          <div className="todo">
            <h3>{actionsHeading(risk, unchecked)}</h3>
            <ol>
              {actions.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ol>
          </div>
        )}
        {links.length > 0 && <TextLinks links={links} />}
        {risk !== 'low' && <HelpLink situation={help} />}
        {points.length > 0 && (
          <div>
            <h3>{pointsHeading(risk)}</h3>
            <ul className={pointStyle === 'chips' ? 'chips' : 'points'}>
              {points.map((p) => (
                <li key={p}>{p}</li>
              ))}
            </ul>
          </div>
        )}
        {children}
      </div>
    </section>
  );
}

/** 점 뒤에서만 줄을 바꿈 (lib/ui.ts breakable) */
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
              {note && <dd className="tip">{note}</dd>}
            </Fragment>
          );
        })}
        {links.length > MAX_TEXT_LINKS && <dd className="tip">그 밖에 {links.length - MAX_TEXT_LINKS}곳</dd>}
      </dl>
    </div>
  );
}

/** 링크 검사 결과. 페이지 위 창(lib/ui.ts showLinkResult)과 같은 구조 */
export function LinkCard({ outcome, title, ref }: { outcome: LinkOutcome; title?: string; ref?: Ref<HTMLElement> }) {
  const { url, text, result: r } = outcome;
  const { hostname, port } = new URL(url);
  const [front, name] = shownHost(hostname);
  const kind = r.risk === 'low' ? 'false_negative' : 'false_positive';
  return (
    <section ref={ref} className={`result tone ${text.tone}`} tabIndex={-1} aria-label={`검사 결과: ${text.title}`}>
      <div className="head">
        {title && <p className="card-title">{title}</p>}
        <div className="verdict">
          <Icon svg={text.tone === 'none' ? ICONS.caution : RISK_ICON[text.tone]} />
          <h2>{text.title}</h2>
        </div>
      </div>
      <div className="body">
        <p className="summary">{text.summary}</p>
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
            공식 사이트 열기
          </a>
        )}
        {r.reasons.length > 0 && (
          <div>
            <h3>{pointsHeading(r.risk)}</h3>
            <ul className="points">
              {r.reasons.map((x) => (
                <li key={x.code}>{x.message}</li>
              ))}
            </ul>
          </div>
        )}
        {r.risk !== 'low' && <HelpLink situation="info" />}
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

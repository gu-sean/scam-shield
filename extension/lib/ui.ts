/**
 * 페이지 위에 띄우는 경고창, 결과 창, 거래 검사 버튼
 * - 페이지 CSS와 섞이지 않게 Shadow DOM에 그림. 모양은 assets/ui.css
 * - 서버 응답과 페이지 글은 textContent로만 넣음 (innerHTML 금지)
 */
import type { Risk, TextCheckResult } from './api';
import {
  actionsHeading,
  AUTO_NOTE,
  COPIED,
  COPY_FAILED,
  COPY_LABEL,
  FEEDBACK_LABEL,
  isUnchecked,
  LINK_FEEDBACK_LABEL,
  LLM_NOTE,
  pointsHeading,
  REPORT_IDENTIFIER_LABEL,
  REPORT_IDENTIFIER_NOTE,
  REPORTED_IDENTIFIER_NOTE,
  resultText,
  RISK_LABEL,
  scoreLabel,
  showsScore,
  UNCHECKED_LABEL,
  uncheckedSummary,
} from './copy';
import { shownHost } from './domain';
import { hostOf } from './history';
import { HELP_LABEL } from './help';
import { ICONS, RISK_ICON } from './icons';
import { LINK_KIND, linkCopyText, type LinkOutcome, MAX_TEXT_LINKS, type TextLink } from './link';
import themeCss from '@/assets/theme.css?inline';
import uiCss from '@/assets/ui.css?inline';

const HOST_ID = 'scam-shield-root';

const STYLE = `
  :host { all: initial; }
  .window { position: fixed; top: 16px; right: 16px; z-index: 2147483647;
    width: min(400px, calc(100% - 32px)); max-height: calc(100vh - 32px);
    font-size: 14px; line-height: 1.55; box-shadow: var(--ss-shadow); animation: ss-in .18s ease-out; }
  .window.large { font-size: 18px; width: min(500px, calc(100% - 32px)); }
  @keyframes ss-in { from { opacity: 0; transform: translateY(-6px); } }
  @media (prefers-reduced-motion: reduce) { .window { animation: none; } }
  dialog { all: unset; }
  dialog::backdrop { background: none; }
  /* 위험도 높은 사이트: 화면을 가려 입력을 멈추게 함 */
  .shade { position: fixed; inset: 0; z-index: 2147483647; background: rgba(15, 23, 42, .72); }
  .shade + .window { inset: 16px; margin: auto; width: min(480px, calc(100% - 32px)); height: fit-content; }
  .shade + .window.large { width: min(600px, calc(100% - 32px)); }
  /* 긴 결과를 내려도 판정과 닫기가 보이게 내용만 스크롤함 */
  .window { display: flex; flex-direction: column; }
  .window .head { flex: none; }
  .window .body { overflow-y: auto; scrollbar-width: thin; }
  .window .body > * { flex: none; }
  .window .body:focus { outline: none; }
  .brand { display: flex; align-items: center; gap: 6px; margin: -4px 0; font-size: 0.86em; font-weight: 600; }
  .brand .icon { font-size: 1.2em; }
  .brand .x { display: inline-flex; margin: 0 -8px 0 auto; padding: 8px; border: 0; border-radius: 999px;
    background: none; color: inherit; font-size: 1.2em; cursor: pointer; }
  .brand .x .icon { font-size: 1em; }
  .brand .x:hover { box-shadow: inset 0 0 0 1px currentColor; }
  .confirm { display: flex; flex-direction: column; gap: 8px; }
  .row { display: flex; flex-wrap: wrap; gap: 8px; }
  /* 좁은 창에 큰 글씨: 주소가 글자 중간에서 끊기지 않게 이름표를 위로 올림 */
  @media (max-width: 420px) {
    .window.large .hosts { grid-template-columns: minmax(0, 1fr); gap: 2px; }
    .window.large .hosts dd + dt { margin-top: 6px; }
  }
  /* 화면을 크게 확대했거나 창이 낮을 때: 머리글을 줄여 읽을 자리를 남김. 점수는 글자로 남음 */
  @media (max-height: 420px) {
    .window { top: 8px; max-height: calc(100vh - 16px); }
    .shade + .window { inset: 8px; }
    .window .head { gap: 4px; padding-block: 8px; }
    .window .meter { display: none; }
  }
  /* 400%까지 확대하면 머리글을 고정할 자리도 없음: 창 전체를 스크롤함 */
  @media (max-height: 260px) {
    .ss .window { display: block; overflow-y: auto; scrollbar-width: thin; }
    .window .body { overflow-y: visible; }
  }
`;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

/** lib/icons.ts의 고정 문자열만 넣음 */
function icon(svg: string): HTMLSpanElement {
  const span = el('span', undefined, 'icon');
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = svg;
  return span;
}

/** 제목 붙은 목록 */
function group(title: string, items: string[], cls: 'todo' | 'chips' | 'points'): HTMLElement {
  const ul = el(cls === 'todo' ? 'ol' : 'ul', undefined, cls === 'todo' ? undefined : cls);
  for (const item of items) ul.append(el('li', item));
  const div = el('div', undefined, cls === 'todo' ? 'todo' : undefined);
  div.append(el('h3', title), ul);
  return div;
}

let largeText = false;

/** 다음에 띄우는 창부터 적용함 */
export function setLargeText(on: boolean): void {
  largeText = on;
}

let closeCurrent: (() => void) | null = null;
/** 사용자가 아직 닫지 않은 사이트 경고. 검사 결과가 그 자리를 잠시 쓴 뒤 다시 띄움 */
let siteWarning: (() => void) | null = null;

/**
 * 창을 띄움. Scam Shield 표시를 붙여 사이트가 띄운 창과 구별하고, ×나 Esc로 닫음
 * - 사용자가 부른 결과: 초점을 옮김 (alertdialog)
 * - 저절로 뜨는 '주의' 경고: 입력 중인 초점을 빼앗지 않음 (alert)
 * - 화면을 가리는 '높음' 경고: 초점을 옮기고 창 안에 가둠 (block)
 */
function mount(
  /** none: 판정이 아닌 안내(오류) */
  risk: Risk | 'none',
  title: string,
  takeFocus: boolean,
  block = false,
  /** 사이트 경고일 때만: 다른 창에 자리를 내준 뒤 다시 띄우는 함수 */
  reopen: (() => void) | null = null,
): { head: HTMLDivElement; body: HTMLDivElement; verdict: HTMLDivElement; close: () => void; open: () => boolean } {
  closeCurrent?.();
  const before = document.activeElement; // 거래 검사 버튼을 숨기면 초점이 사라지므로 그 전에 봄
  coverTradeButton(true);
  if (reopen) siteWarning = reopen;
  document.getElementById(HOST_ID)?.remove();
  const host = el('div');
  host.id = HOST_ID;
  // 페이지 CSS가 경고창을 숨기지 못하게 함 (요소에 직접 쓴 !important가 가장 셈)
  host.style.setProperty('all', 'initial', 'important');
  const shadow = host.attachShadow({ mode: 'closed' });
  const box = el('div', undefined, `window result tone ${risk}${largeText ? ' large' : ''}`);
  box.setAttribute('role', takeFocus ? 'alertdialog' : 'alert');
  if (takeFocus) box.setAttribute('aria-modal', String(block));

  const brand = el('div', undefined, 'brand');
  const x = el('button', undefined, 'x');
  x.append(icon(ICONS.close));
  x.setAttribute('aria-label', '닫기');
  brand.append(icon(ICONS.shield), el('span', 'Scam Shield'), x);

  const verdict = el('div', undefined, 'verdict');
  const heading = el('h2', title);
  heading.id = 'scam-shield-title';
  box.setAttribute('aria-labelledby', heading.id);
  verdict.append(icon(risk === 'none' ? ICONS.caution : RISK_ICON[risk]), heading);
  const head = el('div', undefined, 'head');
  head.append(brand, verdict);
  const body = el('div', undefined, 'body');
  body.tabIndex = -1; // 여기에 초점을 두어야 화살표 키로 스크롤됨
  box.append(head, body);
  const root = el('div', undefined, 'ss');
  if (block) root.append(el('div', undefined, 'shade'));
  root.append(box);
  // 페이지가 띄운 창(dialog)은 z-index로 이길 수 없음. 브라우저의 '맨 위 층'에 올림
  const dialog = block ? el('dialog') : null;
  if (dialog) dialog.append(root);
  else host.popover = 'manual';
  shadow.append(el('style', themeCss + uiCss + STYLE), dialog ?? root);
  const show = () => {
    if (dialog?.open) dialog.close();
    // 페이지의 창이 열려 있으면 그 바깥은 눌리지 않으므로 맨 위 창 안에 붙임
    const open = dialog ? [] : [...document.querySelectorAll('dialog:modal')];
    const onTop = document.elementFromPoint(innerWidth / 2, innerHeight / 2)?.closest('dialog:modal');
    const pageDialog = onTop ?? open.at(-1);
    ((!dialog && pageDialog) || document.documentElement).append(host);
    if (dialog) dialog.showModal();
    else host.showPopover();
    if (takeFocus) body.focus({ preventScroll: true });
  };
  show();
  // 화면을 통째로 다시 그리거나, 경고창을 지우거나 새 창으로 덮는 페이지가 있음. 사용자가 닫기 전에는 다시 띄움
  const covered = () => {
    const r = box.getBoundingClientRect();
    const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return top !== null && top !== host;
  };
  const guard = setInterval(() => {
    if (!host.isConnected || !host.checkVisibility() || covered()) show();
  }, 500);

  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.preventDefault(); // 페이지의 창까지 함께 닫히지 않게
      close();
    }
    if (e.key !== 'Tab' || !block) return;
    const stops = [...box.querySelectorAll<HTMLElement>('a[href], button:not(:disabled)')];
    const now = stops.indexOf(shadow.activeElement as HTMLElement);
    const next = e.shiftKey ? (now <= 0 ? stops.length - 1 : now - 1) : (now + 1) % stops.length;
    e.preventDefault();
    stops[next]?.focus();
  };
  let done = false;
  /** moved: 사용자가 닫은 것이 아니라 새 창에 자리를 내줌 */
  function finish(moved: boolean) {
    if (done) {
      if (reopen && siteWarning === reopen) siteWarning = null; // 자리를 내준 사이에 거둔 경고
      return;
    }
    done = true;
    clearInterval(guard);
    window.removeEventListener('keydown', onKey, true);
    host.remove();
    coverTradeButton(false);
    // 키보드로 쓰던 자리로 돌려보냄
    const onTrade = before?.id === TRADE_ID && document.activeElement === document.body;
    if ((takeFocus || onTrade) && before instanceof HTMLElement) before.focus({ preventScroll: true });
    closeCurrent = null;
    if (moved) return;
    if (reopen) siteWarning = null;
    else siteWarning?.();
  }
  const close = () => finish(false);
  x.addEventListener('click', close);
  dialog?.addEventListener('cancel', (e) => e.preventDefault()); // Esc는 onKey가 맡음
  window.addEventListener('keydown', onKey, true);
  closeCurrent = () => finish(true);
  return { head, body, verdict, close, open: () => !done };
}

export interface UrlWarning {
  risk: Risk;
  reasons: string[];
  officialUrl: string | null;
  attribution: string[];
  advisoryUrl: string | null;
  learnMoreUrl: string | null;
  onIgnore: () => void;
  onHelp: () => void;
  /** '경고가 틀렸어요' 신고. 결과 문구를 돌려줌 */
  onFeedback: () => Promise<ReportOutcome>;
}

export interface ReportOutcome {
  text: string;
  sent: boolean;
}

/** 결과 문구로 바뀌는 신고 버튼. 보내지 못했으면 다시 누를 수 있음 */
function reportButton(label: string, run: () => Promise<ReportOutcome>): HTMLButtonElement {
  const button = el('button', label, 'textlink');
  button.setAttribute('aria-live', 'polite');
  button.addEventListener('click', async () => {
    button.disabled = true;
    button.textContent = '보내는 중…';
    const { text, sent } = await run();
    button.textContent = text;
    button.disabled = sent;
  });
  return button;
}

/** 결과를 가족·지인에게 알릴 수 있게 글로 복사함 */
function copyButton(text: string): HTMLButtonElement {
  const copy = el('button', COPY_LABEL, 'textlink');
  copy.setAttribute('aria-live', 'polite');
  copy.addEventListener('click', () => {
    navigator.clipboard.writeText(text).then(
      () => (copy.textContent = COPIED),
      () => (copy.textContent = COPY_FAILED),
    );
  });
  return copy;
}

/** 판정과 할 일을 읽은 뒤에 보이도록 할 일 아래에 둠 */
function helpButton(open: () => void): HTMLButtonElement {
  const button = el('button', HELP_LABEL, 'textlink brand');
  button.addEventListener('click', open);
  return button;
}

/** 긴 주소를 점이나 붙임표 뒤에서 줄 바꿈함. 글자 중간에서 끊기면(login-check.to / p) 다른 주소로 읽힘 */
function breakable(host: string): (string | HTMLElement)[] {
  return host.split(/(?<=\.)/).flatMap((part) => [part, el('wbr')]);
}

function link(text: string, href: string): HTMLAnchorElement {
  const a = el('a', text);
  a.href = href;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}

/** Safe Browsing 이용 조건: Google 데이터로 경고할 때만 "Advisory provided by Google"과 안내 링크를 붙임 */
function sourceNote(attribution: string[], advisoryUrl: string | null, learnMoreUrl: string | null, lead = ''): HTMLElement {
  const note = el('p', `${lead}${AUTO_NOTE} `, 'note');
  for (const name of attribution) note.append(advisoryUrl ? link(name, advisoryUrl) : name, ' ');
  if (learnMoreUrl) note.append(link('이 위험 더 알아보기', learnMoreUrl));
  return note;
}

/** 검사한 주소와 공식 주소. 나란히 놓아야 다른 글자가 보임 */
function addressBox(label: string, host: string, port: string, officialUrl: string | null, what: string): HTMLElement {
  const hosts = el('dl', undefined, 'hosts');
  // 앞부분은 마음대로 꾸밀 수 있으므로 사이트의 진짜 이름만 강조함
  const [front, name] = shownHost(host);
  const now = el('dd');
  const strong = el('b', undefined, 'now');
  strong.append(...breakable(name + (port && `:${port}`)));
  now.append(...breakable(front), strong);
  hosts.append(el('dt', label), now);
  if (officialUrl) hosts.append(el('dt', '공식 주소'), el('dd', hostOf(officialUrl)));
  if (front && front !== 'www.') hosts.append(el('dd', `굵은 글자가 ${what}의 진짜 이름입니다. 앞부분은 누구나 꾸밀 수 있습니다.`, 'tip'));
  return hosts;
}

/** 글 속 링크가 실제로 가는 곳 (components/ui.tsx TextLinks와 같은 구조) */
function textLinks(links: TextLink[]): HTMLElement {
  const hosts = el('dl', undefined, 'hosts');
  for (const { host, kind, note } of links.slice(0, MAX_TEXT_LINKS)) {
    const [front, name] = shownHost(host);
    const dd = el('dd');
    const strong = el('b', undefined, kind === 'fake' ? 'now' : undefined);
    strong.append(...breakable(name));
    dd.append(...breakable(front), strong);
    hosts.append(el('dt', LINK_KIND[kind]), dd);
    if (note) hosts.append(el('dd', note, 'tip'));
  }
  if (links.length > MAX_TEXT_LINKS) hosts.append(el('dd', `그 밖에 ${links.length - MAX_TEXT_LINKS}곳`, 'tip'));
  const div = el('div');
  div.append(el('h3', '글 속 링크가 가는 곳'), hosts);
  return div;
}

/** 설치 안내의 '경고 미리 보기'. 실제 경고와 같은 창이지만 어느 버튼을 눌러도 닫히기만 함 */
export function showSampleWarning(): void {
  const sent = Promise.resolve({ text: '', sent: true });
  const { body, close } = showUrlWarning(
    {
      risk: 'high',
      reasons: ["'네이버' 이름이 들어 있지만 공식 도메인(naver.com)이 아닙니다"],
      officialUrl: 'https://naver.com',
      attribution: [],
      advisoryUrl: null,
      learnMoreUrl: null,
      onIgnore: () => {},
      onHelp: () => {},
      onFeedback: () => sent,
    },
    { host: 'naver.com.login-check.top', port: '' },
  );
  body.prepend(el('p', '미리 보기입니다. 실제 경고가 아니며, 아무 버튼이나 누르면 닫힙니다.', 'alert notice'));
  body.addEventListener(
    'click',
    (e) => {
      if (!(e.target as Element).closest('a, button')) return;
      e.preventDefault();
      e.stopPropagation();
      close();
    },
    true,
  );
}

export function showUrlWarning(
  w: UrlWarning,
  { host, port } = { host: location.hostname, port: location.port },
): { body: HTMLElement; close: () => void; open: () => boolean } {
  const high = w.risk === 'high';
  const { body, close, open } = mount(
    w.risk,
    high ? '위험한 사이트일 수 있습니다' : '이 사이트를 조심하세요',
    high,
    high,
    () => showUrlWarning(w, { host, port }),
  );
  body.append(
    el('p', '비밀번호·카드번호·인증번호를 입력하지 마세요.', 'summary'),
    addressBox('지금 주소', host, port, w.officialUrl, '이 사이트'),
  );

  // 안전한 쪽만 버튼으로 두고 '믿기'는 작은 글로 둠. 닫기는 위의 ×
  const row = el('div', undefined, 'row');
  if (w.officialUrl) {
    const go = el('a', '공식 사이트로 이동', 'btn primary');
    go.href = w.officialUrl;
    row.append(go);
  }
  if (history.length > 1) {
    const back = el('button', '이전 페이지로', w.officialUrl ? 'btn' : 'btn primary');
    back.addEventListener('click', () => history.back());
    row.append(back);
  }
  if (row.childElementCount) body.append(row);
  body.append(group(pointsHeading(w.risk), w.reasons, 'points'), helpButton(w.onHelp));

  const links = el('div', undefined, 'links');
  const ignore = el('button', '이 사이트 믿기', 'textlink');
  // 잘못 누르면 이 사이트의 경고가 영영 꺼지므로 한 번 더 물음
  ignore.addEventListener('click', () => {
    const ask = el('div', undefined, 'confirm');
    const yes = el('button', '믿고 경고 끄기', 'btn small');
    const no = el('button', '취소', 'btn small primary');
    yes.addEventListener('click', () => {
      w.onIgnore();
      close();
    });
    no.addEventListener('click', () => {
      ask.replaceWith(links);
      ignore.focus();
    });
    const buttons = el('div', undefined, 'row');
    buttons.append(no, yes);
    ask.append(el('p', '앞으로 이 사이트에서는 경고하지 않습니다. 설정에서 되돌릴 수 있습니다.'), buttons);
    links.replaceWith(ask);
    no.focus();
  });
  if (high) {
    const stay = el('button', '위험을 알고 계속 보기', 'textlink');
    stay.addEventListener('click', close);
    links.append(stay);
  }
  links.append(ignore, reportButton('경고가 틀렸어요', w.onFeedback));
  const foot = el('div', undefined, 'foot');
  foot.append(links, sourceNote(w.attribution, w.advisoryUrl, w.learnMoreUrl));
  body.append(foot);
  return { body, close, open };
}

export interface TextResultActions {
  onHelp: () => void;
  onFeedback: () => Promise<ReportOutcome>;
  /** 메시지에 번호·계좌가 있을 때만 */
  onReportIdentifiers: (() => Promise<ReportOutcome>) | null;
}

/** 판정 → 할 일 → 이유 순서. 확장 화면의 카드(components/ui.tsx)와 같은 구조 */
export function showTextResult(r: TextCheckResult, links: TextLink[], actions: TextResultActions): () => void {
  const unchecked = isUnchecked(r);
  const { head, body, verdict, close } = mount(unchecked ? 'none' : r.risk, unchecked ? UNCHECKED_LABEL : RISK_LABEL[r.risk], true);
  if (showsScore(r.risk)) {
    const score = el('span', '위험 점수 ', 'score');
    score.append(el('b', String(r.score)), '/100');
    verdict.append(score);
    const meter = el('div', undefined, 'meter');
    meter.setAttribute('role', 'img');
    meter.setAttribute('aria-label', scoreLabel(r.score));
    const fill = el('span');
    fill.style.width = `${r.score}%`;
    meter.append(fill);
    head.append(meter);
  }
  body.append(el('p', unchecked ? uncheckedSummary(r.summary) : r.summary, 'summary'));
  if (r.reported_identifier) body.append(el('p', REPORTED_IDENTIFIER_NOTE, 'flag'));
  if (r.actions.length) body.append(group(actionsHeading(r.risk, unchecked), r.actions, 'todo'));
  if (links.length) body.append(textLinks(links));
  if (r.risk !== 'low') body.append(helpButton(actions.onHelp));
  if (r.signals.length) body.append(group(pointsHeading(r.risk), r.signals, 'chips'));
  if (r.similar_cases.length) {
    const ul = el('ul', undefined, 'cases');
    for (const c of r.similar_cases) {
      const li = el('li');
      li.append(link(c.title, c.url), el('p', `"${c.excerpt}"`, 'excerpt'), el('p', `출처: ${c.source}`, 'note'));
      ul.append(li);
    }
    const div = el('div');
    div.append(el('h3', '비슷한 실제 사례'), ul);
    body.append(div);
  }
  const buttons = el('div', undefined, 'links');
  // http 페이지에서는 크롬이 복사 기능을 막음
  if (navigator.clipboard) buttons.append(copyButton(resultText(r)));
  buttons.append(reportButton(FEEDBACK_LABEL[r.risk === 'low' ? 'false_negative' : 'false_positive'], actions.onFeedback));
  if (actions.onReportIdentifiers) buttons.append(reportButton(REPORT_IDENTIFIER_LABEL, actions.onReportIdentifiers));
  const foot = el('div', undefined, 'foot');
  foot.append(buttons);
  if (actions.onReportIdentifiers) foot.append(el('p', REPORT_IDENTIFIER_NOTE, 'note'));
  foot.append(sourceNote(r.attribution, r.advisory_url, null, r.llm_used ? `${LLM_NOTE} ` : ''));
  body.append(foot);
  return close;
}

/** 링크 우클릭 검사의 결과. 링크 글자는 꾸밀 수 있으므로 실제로 갈 주소를 보여 줌 */
export function showLinkResult(
  outcome: LinkOutcome,
  actions: Pick<TextResultActions, 'onHelp' | 'onFeedback'>,
): void {
  const { url, text, result: r } = outcome;
  const { body } = mount(text.tone, text.title, true);
  const { hostname, port } = new URL(url);
  body.append(el('p', text.summary, 'summary'), addressBox('가는 주소', hostname, port, r.official_url, '이 링크'));
  if (r.official_url) {
    const row = el('div', undefined, 'row');
    const go = link('공식 사이트 열기', r.official_url);
    go.className = 'btn primary';
    row.append(go);
    body.append(row);
  }
  if (r.reasons.length) body.append(group(pointsHeading(r.risk), r.reasons.map((x) => x.message), 'points'));
  if (r.risk !== 'low') body.append(helpButton(actions.onHelp));
  const links = el('div', undefined, 'links');
  if (navigator.clipboard) links.append(copyButton(linkCopyText(outcome)));
  links.append(reportButton(LINK_FEEDBACK_LABEL[r.risk === 'low' ? 'false_negative' : 'false_positive'], actions.onFeedback));
  const foot = el('div', undefined, 'foot');
  foot.append(links, sourceNote(r.attribution, r.advisory_url, r.learn_more_url));
  body.append(foot);
}

const BUSY_NOTE = {
  text: '고른 글을 사기 수법과 비교하고 있습니다. 전화·계좌번호는 가리고 보냅니다.',
  link: '링크에 들어가지 않고 주소만 확인하고 있습니다.',
  listing: '판매 글을 사기 수법과 비교하고 있습니다. 전화·계좌번호는 가리고 보냅니다.',
};

/** 검사를 기다리는 동안. 결과나 오류 창이 이 자리를 대신함. 창을 닫는 함수를 돌려줌 */
export function showBusy(kind: keyof typeof BUSY_NOTE = 'text'): () => void {
  const { body, verdict, close } = mount('none', '검사 중…', false);
  verdict.firstElementChild?.replaceWith(el('span', undefined, 'spinner'));
  body.append(el('p', BUSY_NOTE[kind]));
  return close;
}

/** 확장이 업데이트되면 이미 열린 페이지의 검사 코드는 연결이 끊김. 새로고침해야 새 코드가 들어옴 */
export function showStale(): void {
  const { body } = mount('none', '새로고침이 필요합니다', true);
  const reload = el('button', '이 페이지 새로고침', 'btn primary');
  reload.addEventListener('click', () => location.reload());
  const row = el('div', undefined, 'row');
  row.append(reload);
  body.append(el('p', 'Scam Shield가 업데이트되어 이 페이지와 연결이 끊겼습니다. 새로고침하면 다시 쓸 수 있습니다.'), row);
}

export function showError(message: string): () => void {
  const { body, close } = mount('none', '검사하지 못했습니다', true);
  body.append(...message.split('\n').map((line) => el('p', line)));
  return close;
}

const TRADE_ID = 'scam-shield-trade';

/** 창이 떠 있는 동안 "이 거래 검사" 버튼을 숨김. 낮은 화면에서는 창에 반쯤 가려져 보임 */
function coverTradeButton(on: boolean): void {
  const style = document.getElementById(TRADE_ID)?.style;
  if (on) style?.setProperty('visibility', 'hidden');
  else style?.removeProperty('visibility');
}
// bottom: 장터 화면 아래의 '구매하기' 막대(약 60~70px) 위로 띄움
const TRADE_STYLE = `
  :host { all: initial; }
  .wrap { position: fixed; right: 16px; bottom: 88px; z-index: 2147483646; display: flex; align-items: center; gap: 4px;
    font-size: 14px; line-height: 1.4; }
  .wrap.large { font-size: 18px; }
  .ss .btn.check { min-height: 0; padding: 10px 16px; border: 1px solid transparent; border-radius: 999px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, .28); }
  .check .icon { font-size: 1.15em; }
  .ss .btn.hide { width: 32px; min-height: 32px; padding: 0; border: 1px solid transparent; border-radius: 999px;
    color: var(--ss-text-muted); box-shadow: 0 1px 6px rgba(15, 23, 42, .25); }
`;

export interface TradeButton {
  /** 다른 화면으로 옮겨 갔을 때 없앰 */
  remove: () => void;
  /** 사용자가 숨기지 않았는데 사라졌는지. 당근처럼 문서를 통째로 다시 그리는 사이트가 버튼을 지움 */
  lost: () => boolean;
  /** 사용자가 ×로 숨겼는지 */
  hidden: () => boolean;
}

/** 중고거래 게시글의 "이 거래 검사" 버튼. 누를 때만 글을 읽어 보냄 */
export function showTradeButton(siteName: string, run: () => Promise<void>): TradeButton {
  document.getElementById(TRADE_ID)?.remove();
  const host = el('div');
  host.id = TRADE_ID;
  const shadow = host.attachShadow({ mode: 'closed', delegatesFocus: true }); // 창을 닫으면 이 버튼으로 초점을 돌려줌
  const wrap = el('div', undefined, largeText ? 'ss wrap large' : 'ss wrap');
  const check = el('button', undefined, 'btn primary check');
  const label = el('span', '이 거래 검사');
  check.append(icon(ICONS.shield), label);
  check.title = `${siteName} 게시글 내용을 사기 수법과 비교합니다 (전화·계좌번호는 가린 뒤 보냄)`;
  let busy = false;
  check.addEventListener('click', async () => {
    if (busy) return;
    busy = true;
    check.setAttribute('aria-disabled', 'true'); // disabled로 두면 돌려준 초점이 옆의 숨기기 버튼으로 감
    label.textContent = '검사 중…';
    try {
      await run();
    } finally {
      busy = false;
      check.removeAttribute('aria-disabled');
      label.textContent = '이 거래 검사';
    }
  });
  const hide = el('button', undefined, 'btn hide');
  hide.append(icon(ICONS.close));
  hide.setAttribute('aria-label', '이 거래 검사 버튼 숨기기');
  hide.title = '숨기기 (방패 아이콘 → 설정에서 아예 끌 수 있습니다)';
  let hiddenByUser = false;
  hide.addEventListener('click', () => {
    hiddenByUser = true;
    host.remove();
  });
  wrap.append(check, hide);
  shadow.append(el('style', themeCss + uiCss + TRADE_STYLE), wrap);
  document.documentElement.append(host);
  return { remove: () => host.remove(), lost: () => !hiddenByUser && !host.isConnected, hidden: () => hiddenByUser };
}

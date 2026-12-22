/**
 * 페이지 위에 띄우는 경고 배너와 결과 패널. 페이지 CSS와 섞이지 않게 Shadow DOM에 그린다.
 * 서버 응답 문자열은 textContent로만 넣는다 (innerHTML 금지).
 */
import type { Risk, TextCheckResult } from './api';
import {
  actionsHeading,
  FEEDBACK_LABEL,
  LLM_NOTE,
  REPORT_IDENTIFIER_LABEL,
  REPORT_IDENTIFIER_NOTE,
  REPORTED_IDENTIFIER_NOTE,
  RISK_LABEL,
} from './copy';
import { ICONS, RISK_ICON } from './icons';
import { THEME_CSS } from './theme';

const HOST_ID = 'scam-shield-root';

// 글자 크기는 모두 em이다. 큰 글씨 설정은 .box의 바탕 크기만 바꾼다. 색은 lib/theme.ts의 --ss-* 값.
// 위험도별 색은 .box의 --tone 하나로 바꾼다.
const STYLE = `
  :host { all: initial; }
  .box { --tone: var(--ss-low); --tone-accent: var(--ss-low-accent); --tone-bg: var(--ss-low-bg); --tone-line: var(--ss-low-line);
    position: fixed; top: 16px; right: 16px; z-index: 2147483647; box-sizing: border-box;
    width: min(380px, calc(100vw - 32px)); max-height: calc(100vh - 32px); overflow: auto;
    font: 14px/1.55 var(--ss-font); color: var(--ss-text); background: var(--ss-surface);
    border: 1px solid var(--tone-line); border-top: 4px solid var(--tone-accent); border-radius: var(--ss-radius);
    padding: 10px 16px 14px; box-shadow: var(--ss-shadow); animation: ss-in .18s ease-out; }
  .box.caution { --tone: var(--ss-caution); --tone-accent: var(--ss-caution-accent); --tone-bg: var(--ss-caution-bg); --tone-line: var(--ss-caution-line); }
  .box.high { --tone: var(--ss-high); --tone-accent: var(--ss-high-accent); --tone-bg: var(--ss-high-bg); --tone-line: var(--ss-high-line); }
  .box.large { font-size: 18px; width: min(480px, calc(100vw - 32px)); }
  @keyframes ss-in { from { opacity: 0; transform: translateY(-6px); } }
  @media (prefers-reduced-motion: reduce) { .box { animation: none; } }
  .box:focus { outline: none; }
  :focus-visible { outline: 3px solid var(--ss-focus); outline-offset: 2px; }
  p, h2, h3 { margin: 0; }
  .brand { display: flex; align-items: center; gap: 6px; font-size: 0.8em; font-weight: 600; color: var(--ss-text-muted); }
  .brand .shield { display: inline-flex; color: var(--ss-brand); font-size: 1.15em; }
  .brand .x { margin-left: auto; display: inline-flex; padding: 6px; border: 0; border-radius: 999px;
    background: none; color: var(--ss-text-muted); font-size: 1.15em; cursor: pointer; }
  .brand .x:hover { background: var(--ss-bg-subtle); color: var(--ss-text); }
  .verdict { display: flex; align-items: center; gap: 8px; margin-top: 4px; color: var(--tone); }
  .verdict .icon { display: inline-flex; font-size: 1.45em; flex: none; }
  h2 { font-size: 1.14em; line-height: 1.35; }
  .score { margin-left: auto; font-weight: 700; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .tag { margin-left: auto; padding: 1px 9px; border-radius: 999px; background: var(--tone-bg); color: var(--tone);
    font-size: 0.8em; font-weight: 700; white-space: nowrap; }
  .meter { height: 6px; margin-top: 8px; border-radius: 999px; background: var(--tone-bg); overflow: hidden; }
  .meter span { display: block; height: 100%; border-radius: inherit; background: var(--tone-accent); }
  .summary { margin-top: 8px; font-weight: 500; }
  .flag { margin-top: 8px; padding: 6px 10px; border-radius: var(--ss-radius-sm); background: var(--ss-high-bg);
    color: var(--ss-high); font-weight: 600; font-size: 0.93em; }
  .chips { display: flex; flex-wrap: wrap; gap: 4px; margin: 8px 0 0; padding: 0; list-style: none; }
  .chips li { padding: 2px 9px; border-radius: 999px; background: var(--tone-bg); color: var(--tone);
    font-size: 0.82em; font-weight: 600; }
  .box:not(.caution):not(.high) .chips li { background: var(--ss-bg-subtle); color: var(--ss-text-muted);
    box-shadow: inset 0 0 0 1px var(--ss-border); }
  h3 { font-size: 0.93em; margin-top: 12px; }
  ul.reasons, ol { margin: 6px 0 0; padding-left: 1.3em; }
  ul.reasons li + li, ol li + li { margin-top: 3px; }
  ul.cases { margin: 6px 0 0; padding: 0; list-style: none; }
  ul.cases li { padding: 8px 10px; border-radius: var(--ss-radius-sm); background: var(--ss-bg-subtle); }
  ul.cases li + li { margin-top: 6px; }
  a { color: var(--ss-brand); }
  ul.cases a { font-weight: 600; }
  .excerpt { margin-top: 2px; font-size: 0.86em; }
  .row { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
  button, a.btn { font: inherit; font-size: 0.93em; padding: 7px 14px; border-radius: var(--ss-radius-sm);
    border: 1px solid var(--ss-border); background: var(--ss-surface); color: var(--ss-text); cursor: pointer;
    text-decoration: none; }
  button:hover:not(:disabled), a.btn:hover { border-color: var(--ss-text-muted); }
  .btn.primary { background: var(--ss-brand); border-color: var(--ss-brand); color: var(--ss-on-brand); font-weight: 600; }
  .btn.primary:hover { background: var(--ss-brand-hover); border-color: var(--ss-brand-hover); }
  button:disabled { cursor: default; color: var(--ss-text-muted); }
  .links { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 10px; }
  button.link { padding: 2px 0; border: 0; background: none; color: var(--ss-text-muted); font-size: 0.86em;
    text-decoration: underline; text-underline-offset: 2px; }
  button.link:hover:not(:disabled) { color: var(--ss-text); }
  button.ghost { border-radius: 999px; font-size: 0.86em; padding: 6px 12px; }
  .note { margin-top: 10px; font-size: 0.8em; color: var(--ss-text-muted); }
  li .note { margin-top: 2px; }
  .foot { margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--ss-border); }
  .foot .note:first-child { margin-top: 0; }
`;

function el<K extends keyof HTMLElementTagNameMap>(tag: K, text?: string, cls?: string): HTMLElementTagNameMap[K] {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

/** 코드에 박힌 아이콘만 넣는다 (lib/icons.ts). 서버 문자열은 여기로 오지 않는다 */
function icon(svg: string, cls: string): HTMLSpanElement {
  const span = el('span', undefined, cls);
  span.setAttribute('aria-hidden', 'true');
  span.innerHTML = svg;
  return span;
}

function list(items: string[], cls?: string, ordered = false): HTMLElement {
  const ul = el(ordered ? 'ol' : 'ul', undefined, cls);
  for (const item of items) ul.append(el('li', item));
  return ul;
}

let largeText = false;

/** 사용자 설정(큰 글씨)을 다음에 띄우는 창부터 적용한다 */
export function setLargeText(on: boolean): void {
  largeText = on;
}

let closeCurrent: (() => void) | null = null;

/**
 * 창을 띄운다. 맨 위에 Scam Shield 표시와 닫기(×)를 둬서, 사이트가 띄운 창이 아니라는 것을 알 수 있게 한다.
 * 제목 줄(위험도 아이콘 + 제목)은 verdict로 돌려주고, 부르는 쪽이 점수나 꼬리표를 붙인다. Esc로 닫는다.
 * - 사용자가 부른 결과(우클릭 검사)는 alertdialog로 열고 초점을 옮겨, 키보드로 곧바로 버튼에 닿게 한다.
 * - 페이지에 들어가자마자 뜨는 경고는 초점을 빼앗지 않고(입력 중인 글자가 경고창으로 가지 않게) role=alert로
 *   화면 읽기 프로그램이 알아서 읽게 한다.
 */
function mount(
  risk: Risk,
  title: string,
  takeFocus: boolean,
): { box: HTMLDivElement; verdict: HTMLDivElement; close: () => void } {
  closeCurrent?.();
  document.getElementById(HOST_ID)?.remove();
  const host = el('div');
  host.id = HOST_ID;
  const shadow = host.attachShadow({ mode: 'closed' });
  const box = el('div', undefined, `box ${risk}${largeText ? ' large' : ''}`);
  box.setAttribute('role', takeFocus ? 'alertdialog' : 'alert');
  if (takeFocus) box.setAttribute('aria-modal', 'false');
  box.tabIndex = -1;

  const brand = el('div', undefined, 'brand');
  const x = el('button', undefined, 'x');
  x.append(icon(ICONS.close, ''));
  x.setAttribute('aria-label', '닫기');
  brand.append(icon(ICONS.shield, 'shield'), el('span', 'Scam Shield'), x);

  const verdict = el('div', undefined, 'verdict');
  const heading = el('h2', title);
  heading.id = 'scam-shield-title';
  box.setAttribute('aria-labelledby', heading.id);
  verdict.append(icon(RISK_ICON[risk], 'icon'), heading);
  box.append(brand, verdict);
  shadow.append(el('style', THEME_CSS + STYLE), box);
  document.documentElement.append(host);

  const onKey = (e: KeyboardEvent) => {
    if (e.key === 'Escape') close();
  };
  function close() {
    document.removeEventListener('keydown', onKey, true);
    host.remove();
    if (closeCurrent === close) closeCurrent = null;
  }
  x.addEventListener('click', close);
  document.addEventListener('keydown', onKey, true);
  closeCurrent = close;
  if (takeFocus) box.focus({ preventScroll: true });
  return { box, verdict, close };
}

export interface UrlWarning {
  risk: Risk;
  reasons: string[];
  officialUrl: string | null;
  attribution: string[];
  advisoryUrl: string | null;
  learnMoreUrl: string | null;
  onIgnore: () => void;
  /** '경고가 틀렸어요' 신고. 결과 문구를 돌려준다 */
  onFeedback: () => Promise<string>;
}

/** 누르면 한 번만 보내고, 결과 문구로 바뀌는 신고 버튼 */
function reportButton(label: string, run: () => Promise<string>, cls: string): HTMLButtonElement {
  const button = el('button', label, cls);
  button.addEventListener('click', async () => {
    button.disabled = true;
    button.textContent = '보내는 중…';
    button.textContent = await run();
  });
  return button;
}

function link(text: string, href: string): HTMLAnchorElement {
  const a = el('a', text);
  a.href = href;
  a.target = '_blank';
  a.rel = 'noopener noreferrer';
  return a;
}

/**
 * Safe Browsing 이용 조건: Google 데이터로 경고할 때만 "Advisory provided by Google"과 안내 링크를 붙인다.
 * 다른 출처(URLhaus, 신고)만으로 띄운 경고에는 붙이지 않는다.
 */
function sourceNote(attribution: string[], advisoryUrl: string | null, learnMoreUrl: string | null): HTMLElement {
  const note = el('p', undefined, 'note');
  for (const name of attribution) {
    note.append(advisoryUrl ? link(name, advisoryUrl) : el('span', name), document.createTextNode('. '));
  }
  if (learnMoreUrl) note.append(link('이 위험에 대해 더 알아보기', learnMoreUrl), document.createTextNode('. '));
  note.append(document.createTextNode('자동 판단이므로 틀릴 수 있습니다.'));
  return note;
}

export function showUrlWarning(w: UrlWarning): void {
  const { box, verdict, close } = mount(w.risk, '이 사이트를 조심하세요', false);
  verdict.append(el('span', RISK_LABEL[w.risk], 'tag'));
  box.append(list(w.reasons, 'reasons'));

  // 안전한 쪽(공식 사이트, 이전 페이지)을 눈에 띄게 두고, '믿기'는 작은 링크로 내린다
  const row = el('div', undefined, 'row');
  if (w.officialUrl) {
    const go = el('a', '공식 사이트로 이동', 'btn primary');
    go.href = w.officialUrl;
    row.append(go);
  } else if (history.length > 1) {
    const back = el('button', '이전 페이지로 돌아가기', 'btn primary');
    back.addEventListener('click', () => history.back());
    row.append(back);
  }
  const dismiss = el('button', '닫기');
  dismiss.addEventListener('click', close);
  row.append(dismiss);
  box.append(row);

  const links = el('div', undefined, 'links');
  const ignore = el('button', '이 사이트 믿기', 'link');
  ignore.addEventListener('click', () => {
    w.onIgnore();
    close();
  });
  links.append(ignore, reportButton('경고가 틀렸어요', w.onFeedback, 'link'));
  box.append(links, sourceNote(w.attribution, w.advisoryUrl, w.learnMoreUrl));
}

export interface TextResultActions {
  onFeedback: () => Promise<string>;
  /** 메시지에 번호·계좌가 있을 때만 */
  onReportIdentifiers: (() => Promise<string>) | null;
}

export function showTextResult(r: TextCheckResult, actions: TextResultActions): void {
  const { box, verdict, close } = mount(r.risk, RISK_LABEL[r.risk], true);
  verdict.append(el('span', `${r.score}점`, 'score'));
  const meter = el('div', undefined, 'meter');
  meter.setAttribute('role', 'img');
  meter.setAttribute('aria-label', `위험 점수 100점 중 ${r.score}점`);
  const fill = el('span');
  fill.style.width = `${Math.max(3, Math.min(100, r.score))}%`;
  meter.append(fill);
  box.append(meter, el('p', r.summary, 'summary'));
  if (r.reported_identifier) box.append(el('p', REPORTED_IDENTIFIER_NOTE, 'flag'));
  if (r.signals.length) {
    const chips = list(r.signals, 'chips');
    chips.setAttribute('aria-label', '발견한 신호');
    box.append(chips);
  }
  if (r.llm_used) box.append(el('p', LLM_NOTE, 'note'));
  // 할 일을 사례보다 먼저: 사례 발췌가 길면 정작 해야 할 일이 아래로 밀린다
  box.append(el('h3', actionsHeading(r.risk)), list(r.actions, undefined, true));
  if (r.similar_cases.length) {
    box.append(el('h3', '비슷한 실제 사례'));
    const ul = el('ul', undefined, 'cases');
    for (const c of r.similar_cases) {
      const li = el('li');
      li.append(link(c.title, c.url), el('div', `"${c.excerpt}"`, 'excerpt'), el('div', `출처: ${c.source}`, 'note'));
      ul.append(li);
    }
    box.append(ul);
  }
  const row = el('div', undefined, 'row');
  row.append(
    reportButton(FEEDBACK_LABEL[r.risk === 'low' ? 'false_negative' : 'false_positive'], actions.onFeedback, 'ghost'),
  );
  if (actions.onReportIdentifiers) {
    row.append(reportButton(REPORT_IDENTIFIER_LABEL, actions.onReportIdentifiers, 'ghost'));
  }
  const dismiss = el('button', '닫기', 'ghost');
  dismiss.addEventListener('click', close);
  row.append(dismiss);
  box.append(row);
  const foot = el('div', undefined, 'foot');
  if (actions.onReportIdentifiers) foot.append(el('p', REPORT_IDENTIFIER_NOTE, 'note'));
  foot.append(el('p', '개인정보는 가린 뒤 분석했습니다.', 'note'), sourceNote(r.attribution, r.advisory_url, null));
  box.append(foot);
}

export function showError(message: string): void {
  const { box, close } = mount('caution', '검사하지 못했습니다', true);
  const dismiss = el('button', '닫기');
  dismiss.addEventListener('click', close);
  const row = el('div', undefined, 'row');
  row.append(dismiss);
  box.append(el('p', message, 'summary'), row);
}

const TRADE_ID = 'scam-shield-trade';
// bottom: 세 사이트 모두 화면 아래에 '구매하기'·'앱에서 보기' 막대(약 60~70px)가 있어, 그 위로 띄운다
const TRADE_STYLE = `
  :host { all: initial; }
  .wrap { position: fixed; right: 16px; bottom: 88px; z-index: 2147483646; display: flex; align-items: center; gap: 4px;
    font: 14px/1.4 var(--ss-font); }
  .wrap.large { font-size: 18px; }
  button { font: inherit; border: none; cursor: pointer; border-radius: 999px; }
  .check { display: inline-flex; align-items: center; gap: 6px; padding: 10px 16px; background: var(--ss-brand);
    color: var(--ss-on-brand); font-weight: 600; box-shadow: 0 4px 14px rgba(15, 23, 42, .28); }
  .check:hover:not(:disabled) { background: var(--ss-brand-hover); }
  .check .i { display: inline-flex; font-size: 1.15em; }
  .check:disabled { background: var(--ss-text-muted); cursor: default; }
  .hide { display: inline-flex; align-items: center; justify-content: center; width: 32px; height: 32px;
    background: var(--ss-surface); color: var(--ss-text-muted); box-shadow: 0 1px 6px rgba(15, 23, 42, .25); }
  .hide:hover { color: var(--ss-text); }
  button:focus-visible { outline: 3px solid var(--ss-focus); outline-offset: 2px; }
`;

export interface TradeButton {
  /** 버튼을 없앤다 (다른 화면으로 옮겨 갔을 때). */
  remove: () => void;
  /** 사용자가 ×로 숨기지 않았는데 화면에서 사라졌는지. 당근처럼 처음 화면을 그리며 문서를 통째로 맞추는
   *  사이트는 확장이 붙인 버튼을 지운다 (2026-12-12 실제 당근 게시글에서 확인). */
  lost: () => boolean;
}

/**
 * 중고거래 게시글 화면 오른쪽 아래에 "이 거래 검사" 버튼을 띄운다. 누를 때만 글을 읽어 보낸다.
 */
export function showTradeButton(siteName: string, run: () => Promise<void>): TradeButton {
  document.getElementById(TRADE_ID)?.remove();
  const host = el('div');
  host.id = TRADE_ID;
  const shadow = host.attachShadow({ mode: 'closed' });
  const wrap = el('div', undefined, largeText ? 'wrap large' : 'wrap');
  const check = el('button', undefined, 'check');
  const label = el('span', '이 거래 검사');
  check.append(icon(ICONS.shield, 'i'), label);
  check.title = `${siteName} 게시글 내용을 사기 수법과 비교합니다 (전화·계좌번호는 가린 뒤 보냄)`;
  check.addEventListener('click', async () => {
    check.disabled = true;
    label.textContent = '검사 중…';
    try {
      await run();
    } finally {
      check.disabled = false;
      label.textContent = '이 거래 검사';
    }
  });
  const hide = el('button', undefined, 'hide');
  hide.append(icon(ICONS.close, ''));
  hide.setAttribute('aria-label', '이 거래 검사 버튼 숨기기');
  let hiddenByUser = false;
  hide.addEventListener('click', () => {
    hiddenByUser = true;
    host.remove();
  });
  wrap.append(check, hide);
  shadow.append(el('style', THEME_CSS + TRADE_STYLE), wrap);
  document.documentElement.append(host);
  return { remove: () => host.remove(), lost: () => !hiddenByUser && !host.isConnected };
}

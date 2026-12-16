/**
 * 팝업·안내 화면·페이지 위 창(Shadow DOM)이 함께 쓰는 디자인 값.
 * 색은 아이콘의 파란 방패에 맞추고, 위험도 글자색(--ss-high 등)은 흰 바탕·어두운 바탕 모두에서 대비 4.5:1 이상으로 골랐다.
 * -accent는 글자가 아닌 띠·막대용 밝은 색이다.
 * 어두운 화면 설정(prefers-color-scheme: dark)이면 어두운 색으로 바뀐다.
 */
export const THEME_CSS = `
:root, :host {
  --ss-font: system-ui, -apple-system, 'Apple SD Gothic Neo', 'Malgun Gothic', sans-serif;
  --ss-brand: #1f5fd6;
  --ss-brand-hover: #1a4fb3;
  --ss-on-brand: #fff;
  --ss-bg: #fff;
  --ss-bg-subtle: #f4f6fa;
  --ss-surface: #fff;
  --ss-text: #1b1f27;
  --ss-text-muted: #5b6372;
  --ss-border: #dde2ea;
  --ss-focus: #f2a900;
  --ss-shadow: 0 8px 28px rgba(15, 23, 42, .18), 0 1px 3px rgba(15, 23, 42, .08);

  --ss-high: #c4231c;
  --ss-high-accent: #d93025;
  --ss-high-bg: #fdeceb;
  --ss-high-line: #f3b7b3;
  --ss-caution: #8a5100;
  --ss-caution-accent: #f0a400;
  --ss-caution-bg: #fff4dc;
  --ss-caution-line: #f2cf86;
  --ss-low: #156c35;
  --ss-low-accent: #1e8e3e;
  --ss-low-bg: #e7f5ec;
  --ss-low-line: #a9dbb9;

  --ss-radius: 12px;
  --ss-radius-sm: 8px;
}
@media (prefers-color-scheme: dark) {
  :root, :host {
    --ss-brand: #6b9eff;
    --ss-brand-hover: #8fb5ff;
    --ss-on-brand: #0d1526;
    --ss-bg: #15181e;
    --ss-bg-subtle: #1d2129;
    --ss-surface: #1f232b;
    --ss-text: #e7eaf0;
    --ss-text-muted: #a3abb9;
    --ss-border: #343a46;
    --ss-shadow: 0 8px 28px rgba(0, 0, 0, .5);

    --ss-high: #ff8f87;
    --ss-high-accent: #ff7b72;
    --ss-high-bg: #3a1f1f;
    --ss-high-line: #6e302c;
    --ss-caution: #ffc65c;
    --ss-caution-accent: #f5b43c;
    --ss-caution-bg: #3a2e16;
    --ss-caution-line: #6b5322;
    --ss-low: #7fd69c;
    --ss-low-accent: #5cc283;
    --ss-low-bg: #18322a;
    --ss-low-line: #2c5c43;
  }
}
`;

/** 페이지 문서에 디자인 값을 넣는다 (팝업·안내 화면용. 페이지 위 창은 Shadow DOM 안에 직접 넣음) */
export function injectTheme(): void {
  const style = document.createElement('style');
  style.textContent = THEME_CSS;
  document.head.prepend(style);
}

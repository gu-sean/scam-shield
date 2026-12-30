"""개인정보처리방침(docs/privacy.md)을 서버가 보여 줄 웹페이지(app/privacy.html)로 바꿈

웹스토어에 넣을 공개 주소(/privacy)가 이 파일을 그대로 보여 줌. docs/는 서버 이미지에 들어가지 않음
privacy.md를 고치면 다시 돌림. tests/test_api.py가 두 파일이 다르면 실패함

    uv run python -m app.jobs.export_privacy
"""

import re
from html import escape
from pathlib import Path

from app.jobs import utf8_console

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "docs" / "privacy.md"
OUT = ROOT / "backend" / "app" / "privacy.html"

PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{ color-scheme: light dark; --ink: #14213d; --line: #d5dcea; --head: #edf2fa; --link: #1d4fa3; --bg: #fff; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --ink: #e6ebf5; --line: #3a4560; --head: #1e2740; --link: #9dbcf5; --bg: #121829; }}
}}
body {{ margin: 0; background: var(--bg); color: var(--ink); line-height: 1.7; word-break: keep-all;
  overflow-wrap: anywhere; font-family: Pretendard, "Malgun Gothic", "Apple SD Gothic Neo", sans-serif; }}
main {{ max-width: 860px; margin: 0 auto; padding: 32px 20px 64px; }}
h1 {{ font-size: 1.7rem; line-height: 1.35; }}
h2 {{ font-size: 1.25rem; margin-top: 2.4em; }}
a {{ color: var(--link); }}
li {{ margin: .3em 0; }}
code {{ font-size: .92em; }}
.table {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; min-width: 620px; font-size: .95rem; }}
th, td {{ border: 1px solid var(--line); padding: 8px 10px; text-align: left; vertical-align: top; }}
th {{ background: var(--head); }}
</style>
</head>
<body>
<main>
{body}
</main>
</body>
</html>
"""


def _inline(text: str) -> str:
    out = []
    for i, part in enumerate(text.split("`")):
        if i % 2:  # 코드 안의 글자는 꾸미지 않음
            out.append(f"<code>{escape(part)}</code>")
            continue
        part = escape(part)
        part = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", part)
        part = re.sub(r"\[([^\]]+)\]\((https://[^)\s]+)\)", r'<a href="\2">\1</a>', part)
        part = re.sub(r"[\w.+-]+@[\w-]+\.[A-Za-z]+(?:\.[A-Za-z]+)*", r'<a href="mailto:\g<0>">\g<0></a>', part)
        out.append(part)
    return "".join(out)


def _cells(line: str, tag: str) -> str:
    return "<tr>" + "".join(f"<{tag}>{_inline(c.strip())}</{tag}>" for c in line.strip("|").split("|")) + "</tr>"


def to_html(markdown: str) -> str:
    """privacy.md에 쓰는 문법만 다룸: 제목, 두 단계 목록, 표, 문단, 굵게, 코드, 링크"""
    out: list[str] = []
    depth = 0  # 열려 있는 목록의 단계
    table = False
    for line in [*markdown.splitlines(), ""]:
        item = re.match(r"( *)- (.+)", line)
        level = (2 if item[1] else 1) if item else 0
        if depth and level <= depth:
            out.append("</li>" + "</ul></li>" * (depth - level if level else depth - 1) + ("" if level else "</ul>"))
        if table and not line.startswith("|"):
            out.append("</table></div>")
            table = False
        if item:
            out.append(("<ul>" if level > depth else "") + f"<li>{_inline(item[2])}")
        elif heading := re.match(r"(#{1,3}) (.+)", line):
            n = len(heading[1])
            out.append(f"<h{n}>{_inline(heading[2])}</h{n}>")
        elif line.startswith("|"):
            if not table:
                out.append('<div class="table"><table>' + _cells(line, "th"))
                table = True
            elif not re.fullmatch(r"[|\s:-]+", line):
                out.append(_cells(line, "td"))
        elif line.strip():
            out.append(f"<p>{_inline(line)}</p>")
        depth = level
    return "\n".join(out)


def render() -> str:
    markdown = SOURCE.read_text(encoding="utf-8")
    title = markdown.splitlines()[0].removeprefix("# ")
    return PAGE.format(title=escape(title), body=to_html(markdown))


def main() -> None:
    utf8_console()
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"{OUT} 에 저장했습니다")


if __name__ == "__main__":
    main()

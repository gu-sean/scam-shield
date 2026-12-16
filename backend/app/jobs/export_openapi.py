"""API 명세(OpenAPI)를 docs/openapi.json으로 내보낸다.

운영 서버는 /docs, /openapi.json을 열지 않으므로(ENV=production), 모바일 앱 등 다른 클라이언트는 이 파일을 본다.
API를 바꾸면 다시 돌린다. tests/test_api.py가 파일이 코드와 다르면 실패한다.

    uv run python -m app.jobs.export_openapi
"""

import json
from pathlib import Path

from app.jobs import utf8_console
from app.main import app

OUT = Path(__file__).resolve().parents[3] / "docs" / "openapi.json"


def render() -> str:
    return json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    utf8_console()
    OUT.write_text(render(), encoding="utf-8", newline="\n")  # Windows에서도 LF로 쓴다 (CI는 리눅스)
    print(f"{OUT} 에 저장했습니다")


if __name__ == "__main__":
    main()

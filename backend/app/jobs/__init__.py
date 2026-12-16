"""운영자가 터미널에서 돌리는 작업들 (피드 동기화, 사례 수집, 평가, 관리)."""

import sys


def utf8_console() -> None:
    """Windows 콘솔 기본 인코딩(cp949)에서도 한글 출력이 깨지지 않게 표준 출력을 UTF-8로 바꾼다."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")

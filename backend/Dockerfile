# Oracle Cloud VM(ARM), Cloud Run 어디서든 같은 이미지로 띄움. 설정은 환경 변수(.env)로 넣음
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    PORT=8000

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app

# bge-m3 모델(약 2.3GB)은 이미지에 넣지 않고 /app/.models 볼륨에 둠 (처음 한 번 collect_cases가 내려받음)
RUN useradd --create-home --uid 10001 app && mkdir -p /app/.models && chown app /app/.models
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import urllib.request,os;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health',timeout=4)"
# 접속 기록(access log)은 끔: 이용자의 IP가 남고(개인정보처리방침과 어긋남), 로그가 계속 커짐
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --no-access-log"]

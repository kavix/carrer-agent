FROM python:3.12-slim

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md ./
COPY src ./src

RUN uv sync --frozen --no-dev

EXPOSE 8000 8001 8002

CMD ["sh", "-c", "/app/.venv/bin/uvicorn carrer_agent.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]

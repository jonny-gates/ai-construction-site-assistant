FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml uv.lock ./
COPY api/pyproject.toml api/
COPY ui/pyproject.toml ui/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-workspace --package site-ui

COPY ui/ ui/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package site-ui

ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /app/ui
EXPOSE 8501
CMD ["streamlit", "run", "/app/ui/src/site_ui/app.py", "--server.port", "8501", "--server.address", "0.0.0.0", "--server.headless", "true"]

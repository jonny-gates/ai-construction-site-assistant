FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependency layer: workspace metadata only, so it is cached until a pyproject or the lock changes.
COPY pyproject.toml uv.lock ./
COPY api/pyproject.toml api/
COPY ui/pyproject.toml ui/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-workspace --package site-api

# Project layer
COPY api/ api/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package site-api

ENV PATH="/app/.venv/bin:$PATH"
WORKDIR /app/api
EXPOSE 8000
CMD ["uvicorn", "site_api.main:app", "--host", "0.0.0.0", "--port", "8000"]

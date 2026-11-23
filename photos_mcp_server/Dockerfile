FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PYTHONOPTIMIZE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Dependency layer: workspace metadata only (uv reads every member's pyproject to load the
# workspace), so it is cached until a pyproject or the lock changes.
COPY pyproject.toml uv.lock ./
COPY api/pyproject.toml api/
COPY ui/pyproject.toml ui/
COPY photos_mcp_server/pyproject.toml photos_mcp_server/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package photos-mcp-server

# Project layer
COPY photos_mcp_server/ photos_mcp_server/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package photos-mcp-server

ENV PATH="/app/.venv/bin:$PATH"

# Non-root user
RUN addgroup --system app && \
    adduser --system --ingroup app app && \
    chown -R app:app /app
USER app

WORKDIR /app/photos_mcp_server
EXPOSE 8000
CMD ["python", "-m", "photos_mcp_server.main"]

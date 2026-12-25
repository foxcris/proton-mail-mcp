# Proton Mail MCP server container
# Multi-stage: dependency layer cached, non-root runtime.
FROM python:3.14-slim AS build

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
WORKDIR /app

# Install dependencies first (cached layer)
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

# Install the project itself
COPY proton_mail_mcp ./proton_mail_mcp
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# --- Runtime ---
FROM python:3.14-slim

RUN useradd --system --uid 1000 --no-create-home mcp
WORKDIR /app
COPY --from=build --chown=mcp:mcp /app/.venv /app/.venv
COPY --from=build --chown=mcp:mcp /app/proton_mail_mcp /app/proton_mail_mcp

ENV PATH="/app/.venv/bin:$PATH" \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8099
USER mcp
EXPOSE 8099

# The server answers 401 without a token; that proves it is alive.
HEALTHCHECK --interval=60s --timeout=10s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request, urllib.error, sys; try:\n urllib.request.urlopen('http://127.0.0.1:8099/mcp')\nexcept urllib.error.HTTPError as e:\n sys.exit(0 if e.code in (400, 401) else 1)\nexcept Exception:\n sys.exit(1)\nsys.exit(0)"]

CMD ["proton-mail-mcp"]

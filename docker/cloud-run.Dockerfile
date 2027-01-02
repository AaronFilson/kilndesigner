# Single-container linux/amd64 image for Google Cloud Run (docs/CLOUD_RUN.md).
# Build from the repository root:
#   docker build -f docker/cloud-run.Dockerfile -t kilndesigner-cloud .

# ---- 1. Build the React/Vite client ----
FROM node:24-alpine AS web-build
WORKDIR /src
COPY package.json package-lock.json tsconfig.base.json ./
COPY packages/api-client/package.json packages/api-client/
COPY web/package.json web/
RUN --mount=type=cache,target=/root/.npm npm ci --no-audit --no-fund
COPY packages/api-client packages/api-client
COPY web web
RUN npm run build --workspace @kilndesigner/web

# ---- 2. Install Python dependencies and workspace packages (linux/amd64) ----
FROM python:3.14-slim-trixie AS py-build
COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=core/pyproject.toml,target=core/pyproject.toml \
    --mount=type=bind,source=cli/pyproject.toml,target=cli/pyproject.toml \
    --mount=type=bind,source=api/pyproject.toml,target=api/pyproject.toml \
    --mount=type=bind,source=worker/pyproject.toml,target=worker/pyproject.toml \
    --mount=type=bind,source=mcp-server/pyproject.toml,target=mcp-server/pyproject.toml \
    uv sync --locked --no-dev --no-install-workspace

COPY pyproject.toml uv.lock ./
COPY core core
COPY cli cli
COPY api api
COPY worker worker
COPY mcp-server mcp-server
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-editable

# ---- 2b. Pre-warm schema: 3 OpenCascade resolved CAD caches into /app/examples/resolved/.cache ----
FROM python:3.14-slim-trixie AS resolved-prewarm
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install --yes --no-install-recommends \
        libgl1 libx11-6 libexpat1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=py-build /app/.venv /app/.venv
COPY examples/resolved /app/examples/resolved
COPY scripts/prewarm_resolved.py /app/scripts/prewarm_resolved.py
ARG PREWARM_MODELS=all
ARG PREWARM_TOLERANCES=4.0
RUN --mount=type=cache,target=/root/.cache/kilndesigner-resolved \
    PREWARM_MODELS="${PREWARM_MODELS}" \
    PREWARM_TOLERANCES="${PREWARM_TOLERANCES}" \
    PREWARM_PERSISTENT_CACHE=/root/.cache/kilndesigner-resolved \
    /app/.venv/bin/python /app/scripts/prewarm_resolved.py /app/examples/resolved /app/examples/resolved/.cache

# ---- 3. Runtime: FastAPI serving /api/* + SPA static client on $PORT (8080) ----
FROM python:3.14-slim-trixie
# OpenCascade links against OpenGL and X11, though nothing here draws on a screen
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install --yes --no-install-recommends \
        ca-certificates libgl1 libx11-6 libexpat1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home kilndesigner \
    && mkdir /data && chown kilndesigner /data
COPY --from=py-build /app/.venv /app/.venv
COPY --from=web-build /src/web/dist /app/web/dist
COPY examples/archive/design2 /app/examples/archive/design2
COPY --from=resolved-prewarm /app/examples/resolved /app/examples/resolved
RUN mkdir -p /app/examples/resolved/.cache \
    && chown -R kilndesigner:kilndesigner /app/examples/resolved/.cache
COPY --chmod=755 docker/cloud-run-entrypoint.sh /app/entrypoint.sh

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    KILNDESIGNER_DATA_DIR=/data \
    KILNDESIGNER_EXAMPLES=/app/examples \
    KILNDESIGNER_STATIC_DIR=/app/web/dist \
    KILNDESIGNER_JOBS=inline \
    PORT=8080

USER kilndesigner
WORKDIR /home/kilndesigner
EXPOSE 8080
ENTRYPOINT ["/app/entrypoint.sh"]

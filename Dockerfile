# The whole game in one container: the Python backend, the built web app, and Claude Code (claude -p) signed in
# with your plan's token (CLAUDE_CODE_OAUTH_TOKEN, a Fly secret), behind logins. See docs/DEPLOY.md.

# 1. build the web app
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# 2. the backend, with Claude Code
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates bash \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# Claude Code runs as its own user, not root
RUN useradd --create-home app
USER app
ENV HOME=/home/app PATH=/home/app/.local/bin:$PATH
RUN curl -fsSL https://claude.ai/install.sh | bash && claude --version

WORKDIR /app/backend
COPY --chown=app backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY --chown=app backend/ ./
RUN uv sync --frozen --no-dev
COPY --chown=app --from=web /web/dist /app/web

# Accounts and each account's things live on the Fly volume at /data, so they survive restarts and new deploys.
# The front server (rehearsal.gate) handles logins and starts one game server per account.
ENV REHEARSAL_BACKEND=cli \
    REHEARSAL_WEB=/app/web \
    REHEARSAL_DATA=/data
EXPOSE 8000
# A new volume belongs to root: hand it to the app user, then run as that user.
USER root
CMD ["sh", "-c", "mkdir -p /data && chown -R app:app /data && exec setpriv --reuid=app --regid=app --init-groups uv run --no-dev uvicorn rehearsal.gate:app --host 0.0.0.0 --port 8000"]

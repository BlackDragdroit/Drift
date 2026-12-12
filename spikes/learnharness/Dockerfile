# Spike: LearnHarness headless, Claude Code CLI as the model provider.
# Builds an unmodified LearnHarness release; nothing of it is copied into Drift.
FROM node:26-bookworm-slim

ARG LH_VERSION=v0.8.0
ARG CLAUDE_CODE_VERSION=latest

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates python3 build-essential \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} \
 && claude --version

RUN useradd -m -u 1001 lh && mkdir -p /data && chown lh:lh /data
USER lh
WORKDIR /home/lh

RUN git clone --depth 1 --branch ${LH_VERSION} https://github.com/amosblomqvist/learnharness.git app
WORKDIR /home/lh/app
RUN npm ci && npm run plugins:setup && npm run build

COPY --chown=lh:lh settings.json /home/lh/default-settings.json
COPY --chown=lh:lh entrypoint.sh /home/lh/entrypoint.sh

ENV NODE_ENV=production \
    LH_DATA_DIR=/data/lh \
    LH_AUTH_FILE=/data/auth.json \
    PORT=3000

EXPOSE 3000
ENTRYPOINT ["sh", "/home/lh/entrypoint.sh"]

# LearnHarness as Drift's planning/teaching service. Builds an unmodified, pinned LearnHarness
# release (AGPL-3.0); nothing of it is copied into Drift. The Claude Code CLI is the model
# provider, authenticated with CLAUDE_CODE_OAUTH_TOKEN (from `claude setup-token`).
# Deployment and the access gate: docs/learnharness-setup.md.
FROM node:26-bookworm-slim

ARG LH_VERSION=v0.8.0
ARG CLAUDE_CODE_VERSION=2.1.341

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates python3 build-essential \
 && rm -rf /var/lib/apt/lists/*

RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} && claude --version

RUN useradd -m -u 1001 lh && mkdir -p /data && chown lh:lh /data
USER lh
WORKDIR /home/lh

RUN git clone --depth 1 --branch ${LH_VERSION} https://github.com/amosblomqvist/learnharness.git app
WORKDIR /home/lh/app
# `next build` (output: standalone) + LearnHarness's own script that completes the server payload.
RUN npm ci && npm run plugins:setup && npm run build && node scripts/build-server.mjs

COPY --chown=lh:lh settings.json /home/lh/default-settings.json
COPY --chown=lh:lh entrypoint.sh /home/lh/entrypoint.sh

ENV NODE_ENV=production \
    LH_DATA_DIR=/data/lh \
    LH_AUTH_FILE=/data/auth.json \
    HOSTNAME=0.0.0.0 \
    PORT=3000

EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:'+process.env.PORT+'/').then(r=>process.exit(r.status<500?0:1)).catch(()=>process.exit(1))"
ENTRYPOINT ["sh", "/home/lh/entrypoint.sh"]

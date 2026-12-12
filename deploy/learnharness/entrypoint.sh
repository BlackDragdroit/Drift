#!/bin/sh
# First start: seed settings (Claude Code opt-in + model slots) and an empty key store.
set -e
mkdir -p "$LH_DATA_DIR"
[ -f "$LH_DATA_DIR/settings.json" ] || cp /home/lh/default-settings.json "$LH_DATA_DIR/settings.json"
[ -f "$LH_AUTH_FILE" ] || echo '{}' > "$LH_AUTH_FILE"
if [ -z "$LH_ALLOWED_HOSTS" ]; then
  echo "LH_ALLOWED_HOSTS is not set: the public host name will be refused." >&2
fi
exec node /home/lh/app/.next/standalone/server.js

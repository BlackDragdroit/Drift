#!/bin/sh
# First start: seed settings (Claude Code opt-in + model slots) and an empty auth file.
set -e
mkdir -p "$LH_DATA_DIR"
[ -f "$LH_DATA_DIR/settings.json" ] || cp /home/lh/default-settings.json "$LH_DATA_DIR/settings.json"
[ -f "$LH_AUTH_FILE" ] || echo '{}' > "$LH_AUTH_FILE"
exec npx next start -H 0.0.0.0 -p "$PORT"

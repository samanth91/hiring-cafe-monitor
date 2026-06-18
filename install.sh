#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

echo "Setting up hiring.cafe monitor in $ROOT"

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python -m playwright install chromium

if [[ ! -f config.json ]]; then
  cp config.example.json config.json
  echo "Created config.json from template."
fi

if [[ ! -f profile.json ]]; then
  cp profile.example.json profile.json
  echo "Created profile.json from template. Edit it with your real info before enabling apply."
fi

mkdir -p data logs

PLIST_SRC="$ROOT/com.hiringcafe.monitor.plist"
PLIST_DST="$HOME/Library/LaunchAgents/com.hiringcafe.monitor.plist"
INTERVAL_HOURS=$(python3 - <<'PY'
import json
from pathlib import Path
cfg = json.loads(Path('config.json').read_text())
print(cfg.get('schedule', {}).get('interval_hours', 4))
PY
)
INTERVAL_SECONDS=$((INTERVAL_HOURS * 3600))

sed "s|__ROOT__|$ROOT|g; s|__INTERVAL__|$INTERVAL_SECONDS|g" "$PLIST_SRC" > "$PLIST_DST"

launchctl bootout "gui/$(id -u)" "$PLIST_DST" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST_DST"
launchctl enable "gui/$(id -u)/com.hiringcafe.monitor"
launchctl kickstart -k "gui/$(id -u)/com.hiringcafe.monitor"

echo ""
echo "Installed and scheduled every ${INTERVAL_HOURS} hour(s)."
echo "Logs: $ROOT/logs/monitor.log"
echo ""
echo "Next steps:"
echo "  1. Edit $ROOT/profile.json with your resume path and contact info"
echo "  2. Run a test fetch: make run"
echo "  3. To enable assisted applications, set apply.enabled=true in config.json"
echo "  4. Keep apply.dry_run=true until you've verified a few forms"
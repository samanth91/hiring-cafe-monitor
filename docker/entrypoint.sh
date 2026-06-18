#!/usr/bin/env bash
set -euo pipefail

export HCM_DATA_DIR="${HCM_DATA_DIR:-/data}"
export HCM_CONFIG="${HCM_CONFIG:-/data/config.json}"
export HCM_PROFILE="${HCM_PROFILE:-/data/profile.json}"
export HCM_DB="${HCM_DB:-/data/jobs.db}"
export HCM_RESUME_DIR="${HCM_RESUME_DIR:-/resume}"
export HCM_DISABLE_MACOS_NOTIFY="${HCM_DISABLE_MACOS_NOTIFY:-true}"

mkdir -p "${HCM_DATA_DIR}/resumes" "${HCM_DATA_DIR}/logs" "${HCM_RESUME_DIR}"

init_data() {
  if [[ ! -f "${HCM_CONFIG}" ]]; then
    cp /app/docker/defaults/config.json "${HCM_CONFIG}"
    echo "Created ${HCM_CONFIG}"
  fi
  if [[ ! -f "${HCM_PROFILE}" ]]; then
    cp /app/docker/defaults/profile.json "${HCM_PROFILE}"
    echo "Created ${HCM_PROFILE}"
  fi
  if [[ -z "$(find "${HCM_RESUME_DIR}" -maxdepth 1 -name '*.yaml' -print -quit 2>/dev/null)" ]]; then
    cp /app/resume-templates/*.yaml "${HCM_RESUME_DIR}/"
    echo "Seeded resume templates into ${HCM_RESUME_DIR}"
  fi
}

schedule_loop() {
  init_data
  local interval_hours
  interval_hours="$(python - <<'PY'
import json, os
with open(os.environ["HCM_CONFIG"]) as f:
    print(json.load(f).get("schedule", {}).get("interval_hours", 4))
PY
)"
  local interval_seconds=$((interval_hours * 3600))
  echo "Scheduler started: every ${interval_hours}h"
  while true; do
    echo "=== $(date -u +%Y-%m-%dT%H:%M:%SZ) run ===" | tee -a "${HCM_DATA_DIR}/logs/monitor.log"
    python /app/main.py run 2>&1 | tee -a "${HCM_DATA_DIR}/logs/monitor.log" || true
    sleep "${interval_seconds}"
  done
}

cmd="${1:-run}"
shift || true

case "${cmd}" in
  init)
    init_data
    echo "Data directory ready at ${HCM_DATA_DIR}"
    echo "Resume templates at ${HCM_RESUME_DIR}"
    ;;
  schedule)
    schedule_loop
    ;;
  serve)
    init_data
    exec uvicorn api:app --host "${HCM_API_HOST:-0.0.0.0}" --port "${HCM_API_PORT:-8080}"
    ;;
  shell)
    exec bash "$@"
    ;;
  *)
    init_data
    exec python /app/main.py "${cmd}" "$@"
    ;;
esac
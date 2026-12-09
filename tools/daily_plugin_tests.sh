#!/usr/bin/env bash
# Daily live-test runner for the xscrape collection.
#
# Cron entry:
#   17 4 * * * /home/jared/xscrape/tools/daily_plugin_tests.sh
#
# Writes detailed results under logs/live-tests/ and appends stdout/stderr to
# logs/live-tests/cron.log. Uses flock so a manual run cannot overlap the cron
# run (and vice versa).
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT/logs/live-tests"
mkdir -p "$LOG_DIR"

export NO_PROXY="localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin"
export no_proxy="$NO_PROXY"

exec 9>"$LOG_DIR/.run.lock"
if ! /usr/bin/flock -n 9; then
  echo "$(date -Is) another live test run is active; skipping" >>"$LOG_DIR/cron.log"
  exit 0
fi

cd "$ROOT"
exec /usr/bin/python3 "$ROOT/tools/live_plugin_tests.py" "$@" >>"$LOG_DIR/cron.log" 2>&1

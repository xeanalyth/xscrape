#!/usr/bin/env bash
# Run the offline test suite with whichever Python has the test dependencies.
#
# Usage:
#   builder/test.sh [pytest args...]
#
# Selection order:
#   1. $XSCRAPE_TEST_PYTHON (also read from the gitignored .env.dev)
#   2. python3, if pytest is importable
#   3. `uv run --no-project --with ...` as a last resort
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Optional local-only settings, including XSCRAPE_TEST_PYTHON. Values already
# set in the environment win over the file.
# shellcheck source=builder/local_env.sh
. "$ROOT/builder/local_env.sh"
load_local_env "$ROOT/.env.dev"

has_pytest() {
  "$1" -c 'import pytest' >/dev/null 2>&1
}

if [[ -n "${XSCRAPE_TEST_PYTHON:-}" ]]; then
  python="$XSCRAPE_TEST_PYTHON"
elif command -v python3 >/dev/null && has_pytest python3; then
  python=python3
else
  python=""
fi

if [[ -n "$python" ]]; then
  exec "$python" -m pytest -q "$@"
fi

if ! command -v uv >/dev/null; then
  echo "No Python with pytest found. Set XSCRAPE_TEST_PYTHON or install uv." >&2
  exit 1
fi

exec uv run --no-project \
  --with pytest --with PyYAML --with requests --with lxml \
  --with curl_cffi --with fastbencode --with yt-dlp \
  python -m pytest -q "$@"

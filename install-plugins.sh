#!/usr/bin/env bash
# Install backend/UI plugins from this repository into Stash and reload them.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
STASH_CONTAINER="${STASH_CONTAINER:-stash}"
STASH_PLUGINS="${STASH_PLUGINS:-/root/.stash/plugins}"
STASH_GRAPHQL_URL="${STASH_GRAPHQL_URL:-http://10.10.10.6:9999/graphql}"

[ -d "$ROOT/plugins" ] || { echo "no plugins/ directory" >&2; exit 1; }

installed=0
for src in "$ROOT"/plugins/*/; do
  [ -d "$src" ] || continue
  name="$(basename "$src")"
  docker exec "$STASH_CONTAINER" mkdir -p "$STASH_PLUGINS/$name"
  for file in "$src"*; do
    [ -f "$file" ] || continue
    docker cp "$file" "$STASH_CONTAINER:$STASH_PLUGINS/$name/$(basename "$file")" \
      >/dev/null
  done
  echo "plugin: $name"
  installed=$((installed + 1))
done

if command -v curl >/dev/null 2>&1; then
  echo "Reloading Stash plugins..."
  curl -fsS --max-time 20 -X POST "$STASH_GRAPHQL_URL" \
    -H 'Content-Type: application/json' \
    -d '{"query":"mutation { reloadPlugins }"}' >/dev/null
  echo "Stash plugins reloaded."
fi

echo "Installed $installed plugin(s)."

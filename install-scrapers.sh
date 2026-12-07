#!/usr/bin/env bash
# Install every scraper package into getdown (yt-dlp plugins) and Stash
# (script/XPath scrapers), then reload Stash's scraper index.
#
# Existing Stash installations keep whichever YAML variant is already present
# (for example <site>-script.yml); new installs default to <site>.yml.
#
# Overridable paths:
#   GETDOWN_PLUGINS           default /home/jared/getdown/plugins
#   STASH_SCRAPERS            default /data/stash/config/scrapers/xscrape
#   STASH_GRAPHQL_URL         default http://10.10.10.6:9999/graphql
#   STASH_CONTAINER           default stash
#   STASH_CONTAINER_SCRAPERS  default /root/.stash/scrapers/xscrape
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
GETDOWN_PLUGINS="${GETDOWN_PLUGINS:-/home/jared/getdown/plugins}"
STASH_SCRAPERS="${STASH_SCRAPERS:-/data/stash/config/scrapers/xscrape}"
STASH_GRAPHQL_URL="${STASH_GRAPHQL_URL:-http://10.10.10.6:9999/graphql}"
STASH_CONTAINER="${STASH_CONTAINER:-stash}"
STASH_CONTAINER_SCRAPERS="${STASH_CONTAINER_SCRAPERS:-/root/.stash/scrapers/xscrape}"

installed=0
skipped=0

# Overwrite an existing file in place (the Stash directories are root-owned but
# the deployed files themselves are writable by jared).  Fall back to `install`
# for new files when the directory allows it.
put_via_docker() {
  local src=$1
  local dst=$2
  local rel
  [ -n "$STASH_CONTAINER" ] || return 1
  case "$dst" in
    "$STASH_SCRAPERS"/*) rel=${dst#"$STASH_SCRAPERS"/} ;;
    *) return 1 ;;
  esac
  command -v docker >/dev/null 2>&1 || return 1
  docker cp "$src" "$STASH_CONTAINER:$STASH_CONTAINER_SCRAPERS/$rel" \
    >/dev/null 2>&1
}

put() {
  local src=$1
  local dst=$2
  local mode=$3
  if [ -e "$dst" ]; then
    if ! cp "$src" "$dst" 2>/dev/null; then
      if ! put_via_docker "$src" "$dst"; then
        echo "  cannot write $dst (run as root)" >&2
        return 1
      fi
    fi
  elif ! install -m "$mode" "$src" "$dst" 2>/dev/null; then
    if ! put_via_docker "$src" "$dst"; then
      echo "  cannot create $dst (run as root)" >&2
      return 1
    fi
  fi
  chmod "$mode" "$dst" 2>/dev/null || true
}

for src in "$ROOT"/*/; do
  src="${src%/}"
  site="$(basename "$src")"
  # *-legacy packages are kept in the repo for reference only. Installing them
  # alongside their replacements makes Stash load duplicate scrapers and
  # produces conflict/noise (for example duplicate HotGuysFuck/Kink/ManyVids
  # entries and repeated date-parse warnings). Torrent is intentionally not
  # installed: local torrent files are rarely used here.
  case "$site" in .*|__pycache__|*-legacy|torrent|iporntv) continue;; esac

  # Skip directories that are not scraper packages.
  if [ ! -d "$src/yt_dlp_plugins" ] \
      && ! compgen -G "$src/*.yml" >/dev/null \
      && ! compgen -G "$src/*_scraper.py" >/dev/null; then
    continue
  fi

  if [ -d "$src/yt_dlp_plugins" ]; then
    dst="$GETDOWN_PLUGINS/$site/yt_dlp_plugins"
    mkdir -p "$(dirname "$dst")"
    rsync -a --delete --exclude='__pycache__' --exclude='*.swp' \
      "$src/yt_dlp_plugins/" "$dst/" \
      || echo "getdown: $site (partial sync; check permissions)" >&2
    echo "getdown: $site"
  fi

  dst="$STASH_SCRAPERS/$site"
  if [ ! -d "$dst" ]; then
    if ! mkdir -p "$dst" 2>/dev/null; then
      if ! docker exec "$STASH_CONTAINER" \
          mkdir -p "$STASH_CONTAINER_SCRAPERS/$site" 2>/dev/null; then
        echo "stash:   $site (skipped: cannot create $dst)" >&2
        skipped=$((skipped + 1))
        continue
      fi
    fi
  fi

  # Sync the YAML variant(s) already installed.  For a fresh install, use
  # <site>.yml, or all YAMLs when there is no site-named file (kvs).
  ymls=()
  if [ "$site" = "kvs" ]; then
    # kvs is a shared multi-site package; keep every site YAML in sync.
    while IFS= read -r path; do
      ymls+=("$(basename "$path")")
    done < <(find "$src" -maxdepth 1 -type f -name '*.yml' | sort)
  else
    while IFS= read -r name; do
      ymls+=("$name")
    done < <(find "$dst" -maxdepth 1 -type f -name '*.yml' -printf '%f\n' \
             | sort)
  fi
  if [ ${#ymls[@]} -eq 0 ]; then
    if [ -f "$src/$site.yml" ]; then
      ymls=("$site.yml")
    else
      while IFS= read -r path; do
        ymls+=("$(basename "$path")")
      done < <(find "$src" -maxdepth 1 -type f -name '*.yml' | sort)
    fi
  fi
  for name in "${ymls[@]}"; do
    if [ -f "$src/$name" ]; then
      put "$src/$name" "$dst/$name" 0644 || true
    fi
  done

  for script in "$src"/*_scraper.py; do
    [ -f "$script" ] || continue
    put "$script" "$dst/$(basename "$script")" 0755 || true
  done

  # Sites using a <site>-script.yml variant are installed without a manifest,
  # matching the existing layout (the manifest lists the main YAML).
  script_variant=0
  for name in "${ymls[@]}"; do
    case "$name" in *-script.yml) script_variant=1;; esac
  done
  if [ -f "$src/manifest" ] \
      && { [ -f "$dst/manifest" ] || [ "$script_variant" -eq 0 ]; }; then
    if ! put "$src/manifest" "$dst/manifest" 0644; then
      echo "stash:   $site (manifest not written; run as root)" >&2
    fi
  fi

  if [ -f "$dst/README.md" ] && [ -f "$src/README.md" ]; then
    put "$src/README.md" "$dst/README.md" 0644 || true
  fi

  echo "stash:   $site"
  installed=$((installed + 1))
done

if command -v curl >/dev/null 2>&1; then
  echo "Reloading Stash scrapers..."
  curl -fsS --max-time 20 -X POST "$STASH_GRAPHQL_URL" \
    -H 'Content-Type: application/json' \
    -d '{"query":"mutation { reloadScrapers }"}' >/dev/null
  echo "Stash scraper index reloaded."
else
  echo "curl not found; reload Stash scrapers manually." >&2
fi

echo "Installed $installed package(s); skipped $skipped."

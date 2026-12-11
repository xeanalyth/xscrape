#!/usr/bin/env bash
# Install every scraper package into getdown (yt-dlp plugins) and Stash
# (script/XPath scrapers), then reload Stash's scraper index.
#
# yt-dlp plugins are merged into one <GETDOWN_PLUGINS>/xscrape/yt_dlp_plugins
# package by tools/install_ytdlp_plugins.py, which also removes the per-site
# plugin directories left by earlier installs.
#
# Each package installs its <site>.yml; any other installed YAML variant is
# removed so Stash never sees two scrapers declaring the same URLs. kvs keeps
# all of its site YAMLs.
#
# _xscrape_shared and the _xscrape_* family packages are deployed like normal
# packages. Shared package top-level scripts and manifests go through the
# generic path, and xscrape_common/ is synced separately. Family packages
# (for example _xscrape_aylo) have every top-level .py module copied so site
# scripts can import them through ../<family>/.
#
# Package sources are discovered under scrapers/ (manifest-driven), matching
# the community scrapers-repo-template layout. Installed paths do not change.
#
# getdown loads yt-dlp plugins once at daemon startup, so the running process
# keeps using the previous plugin code after a sync. At the end the daemon is
# asked to reload through its HTTP API (which re-execs in place and requeues
# active downloads); a systemd restart is the fallback. Set GETDOWN_RESTART=0
# to skip both.
#
# Overridable paths:
# Package sources live under scrapers/ (manifest-driven).
#
#   GETDOWN_PLUGINS           default /home/jared/getdown/plugins
#   GETDOWN_SERVICE           default getdown
#   GETDOWN_RELOAD_URL        default http://127.0.0.1:7093/api/reload-plugins
#   GETDOWN_RESTART           default 1
#   STASH_SCRAPERS            default /data/stash/config/scrapers/xscrape
#   STASH_GRAPHQL_URL         default http://10.10.10.6:9999/graphql
#   STASH_CONTAINER           default stash
#   STASH_CONTAINER_SCRAPERS  default /root/.stash/scrapers/xscrape
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PACKAGES="$ROOT/scrapers"
GETDOWN_PLUGINS="${GETDOWN_PLUGINS:-/home/jared/getdown/plugins}"
GETDOWN_SERVICE="${GETDOWN_SERVICE:-getdown}"
GETDOWN_RELOAD_URL="${GETDOWN_RELOAD_URL:-http://127.0.0.1:7093/api/reload-plugins}"
GETDOWN_RESTART="${GETDOWN_RESTART:-1}"
STASH_SCRAPERS="${STASH_SCRAPERS:-/data/stash/config/scrapers/xscrape}"
STASH_GRAPHQL_URL="${STASH_GRAPHQL_URL:-http://10.10.10.6:9999/graphql}"
STASH_CONTAINER="${STASH_CONTAINER:-stash}"
STASH_CONTAINER_SCRAPERS="${STASH_CONTAINER_SCRAPERS:-/root/.stash/scrapers/xscrape}"

installed=0
skipped=0
plugins_changed=0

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

# Sync a directory tree without deleting unrelated files that may already be
# in the installed package. Prefer a direct rsync, then fall back to copying
# the contents through docker for root-owned Stash directories.
put_tree() {
  local src=$1
  local dst=$2
  local rel
  if rsync -a --exclude='__pycache__' --exclude='*.pyc' \
      "$src/" "$dst/" 2>/dev/null; then
    return 0
  fi
  if mkdir -p "$dst" 2>/dev/null \
      && rsync -a --exclude='__pycache__' --exclude='*.pyc' \
        "$src/" "$dst/" 2>/dev/null; then
    return 0
  fi
  case "$dst" in
    "$STASH_SCRAPERS"/*) rel=${dst#"$STASH_SCRAPERS"/} ;;
    *) return 1 ;;
  esac
  command -v docker >/dev/null 2>&1 || return 1
  docker exec "$STASH_CONTAINER" \
    mkdir -p "$STASH_CONTAINER_SCRAPERS/$rel" >/dev/null 2>&1 || return 1
  docker cp "$src/." \
    "$STASH_CONTAINER:$STASH_CONTAINER_SCRAPERS/$rel" >/dev/null 2>&1
}

# Hash the installed yt-dlp plugin tree (contents, deletions included) so the
# getdown reload below only runs when something actually changed.
plugins_hash() {
  local root=$1
  [ -d "$root" ] || return 0
  command -v sha256sum >/dev/null 2>&1 || return 0
  ( cd "$root" \
      && find . -type f ! -path '*/__pycache__/*' ! -name '*.pyc' \
           ! -name '*.pyo' ! -name '*.swp' -print0 2>/dev/null \
      | sort -z | xargs -0r sha256sum ) 2>/dev/null \
    | sha256sum | cut -d' ' -f1
}

for src in "$PACKAGES"/*/; do
  src="${src%/}"
  site="$(basename "$src")"
  # *-legacy packages are kept in the repo for reference only. Installing them
  # alongside their replacements makes Stash load duplicate scrapers and
  # produces conflict/noise (for example duplicate HotGuysFuck/Kink/ManyVids
  # entries and repeated date-parse warnings). Torrent is intentionally not
  # installed: local torrent files are rarely used here.
  case "$site" in .*|__pycache__|*-legacy|torrent) continue;; esac

  # Skip directories that are not scraper packages. Shared/family packages
  # (_xscrape_*) are packages even when they only ship runtime modules.
  is_family=0
  case "$site" in _xscrape_*) is_family=1;; esac
  if [ "$is_family" -eq 0 ] \
      && [ ! -d "$src/yt_dlp_plugins" ] \
      && ! compgen -G "$src/*.yml" >/dev/null \
      && ! compgen -G "$src/*_scraper.py" >/dev/null; then
    continue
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

  # Use <site>.yml. kvs keeps every site YAML; otherwise fall back to every
  # YAML in the package.
  ymls=()
  if [ "$site" = "kvs" ]; then
    # kvs is a shared multi-site package; keep every site YAML in sync.
    while IFS= read -r path; do
      ymls+=("$(basename "$path")")
    done < <(find "$src" -maxdepth 1 -type f -name '*.yml' | sort)
  elif [ -f "$src/$site.yml" ]; then
    ymls=("$site.yml")
  else
    while IFS= read -r path; do
      ymls+=("$(basename "$path")")
    done < <(find "$src" -maxdepth 1 -type f -name '*.yml' | sort)
  fi
  for name in "${ymls[@]}"; do
    if [ -f "$src/$name" ]; then
      put "$src/$name" "$dst/$name" 0644 || true
    fi
  done

  # Drop the other YAML variant so Stash does not load both scrapers.
  if [ "$site" != "kvs" ]; then
    for installed_yml in "$dst"/*.yml; do
      [ -f "$installed_yml" ] || continue
      name="$(basename "$installed_yml")"
      keep=0
      for wanted in "${ymls[@]}"; do
        [ "$name" = "$wanted" ] && keep=1
      done
      [ "$keep" -eq 1 ] && continue
      if ! rm -f "$installed_yml" 2>/dev/null; then
        rel=${dst#"$STASH_SCRAPERS"/}
        docker exec "$STASH_CONTAINER" \
          rm -f "$STASH_CONTAINER_SCRAPERS/$rel/$name" 2>/dev/null || true
      fi
    done
  fi

  if [ "$is_family" -eq 1 ] && [ "$site" != "_xscrape_shared" ]; then
    # Family packages expose modules that site scripts import directly, not
    # only the conventional *_scraper.py entry points.
    for script in "$src"/*.py; do
      [ -f "$script" ] || continue
      put "$script" "$dst/$(basename "$script")" 0644 || true
    done
  else
    for script in "$src"/*_scraper.py; do
      [ -f "$script" ] || continue
      put "$script" "$dst/$(basename "$script")" 0755 || true
    done
  fi

  # The shared package carries runtime modules in a subdirectory. The generic
  # package copy above only handles top-level files, so sync xscrape_common/
  # without deleting anything else already installed beside it.
  if [ "$site" = "_xscrape_shared" ] && [ -d "$src/xscrape_common" ]; then
    if ! put_tree "$src/xscrape_common" "$dst/xscrape_common"; then
      echo "  cannot sync $dst/xscrape_common (run as root)" >&2
    fi
  fi

  if [ -f "$src/manifest" ]; then
    if ! put "$src/manifest" "$dst/manifest" 0644; then
      echo "stash:   $site (manifest not written; run as root)" >&2
    fi
  fi

  if [ -f "$dst/README.md" ] && [ -f "$src/README.md" ]; then
    put "$src/README.md" "$dst/README.md" 0644 || true
  fi

  # Stash loads one scraper per YAML path, so a second case-variant directory
  # (for example "BiGuysFuck" next to "biguysfuck") registers the same actions
  # twice. Keep the directory just updated and remove the stale siblings.
  while IFS= read -r other; do
    [ -n "$other" ] || continue
    [ "$other" = "$dst" ] && continue
    if rm -rf "$other" 2>/dev/null; then
      echo "  removed duplicate case directory: $(basename "$other")" >&2
    else
      rel=${other#"$STASH_SCRAPERS"/}
      if docker exec "$STASH_CONTAINER" \
          rm -rf "$STASH_CONTAINER_SCRAPERS/$rel" 2>/dev/null; then
        echo "  removed duplicate case directory: $rel" >&2
      else
        echo "  cannot remove duplicate directory $other (run as root)" >&2
      fi
    fi
  done < <(find "$STASH_SCRAPERS" -maxdepth 1 -type d -iname "$site" \
    -print 2>/dev/null || true)

  echo "stash:   $site"
  installed=$((installed + 1))
done

# yt-dlp treats every entry in a plugin directory as a plugin root. Merge every
# package's extractors into one xscrape/yt_dlp_plugins package instead of one
# directory per site; the installer also prunes the per-site directories left
# by earlier versions of this script.
plugins_before="$(plugins_hash "$GETDOWN_PLUGINS")"
if python3 "$ROOT/tools/install_ytdlp_plugins.py" \
    --getdown "$GETDOWN_PLUGINS" --no-user --no-reload; then
  plugins_after="$(plugins_hash "$GETDOWN_PLUGINS")"
  if [ "$plugins_before" != "$plugins_after" ]; then
    plugins_changed=1
  fi
else
  echo "getdown: yt-dlp plugin install failed (see above)" >&2
fi

if command -v curl >/dev/null 2>&1; then
  echo "Reloading Stash scrapers..."
  curl -fsS --max-time 20 -X POST "$STASH_GRAPHQL_URL" \
    -H 'Content-Type: application/json' \
    -d '{"query":"mutation { reloadScrapers }"}' >/dev/null
  echo "Stash scraper index reloaded."
else
  echo "curl not found; reload Stash scrapers manually." >&2
fi

# getdown caches imported plugin modules for the life of the process, so a
# freshly synced extractor is ignored until the daemon restarts. Do it here so
# a redeploy never leaves getdown running the previous plugin code.
if [ "$GETDOWN_RESTART" = "1" ]; then
  if [ "$plugins_changed" -eq 0 ]; then
    echo "getdown: no plugin changes; not reloading."
  else
    reloaded=0
    if command -v curl >/dev/null 2>&1; then
      # getdown re-execs itself and requeues active downloads, so no sudo or
      # systemd restart is needed. Honour the ingest token when configured.
      reload_auth=()
      if [ -n "${GETDOWN_INGEST_TOKEN:-}" ]; then
        reload_auth=(-H "X-API-Key: $GETDOWN_INGEST_TOKEN")
      fi
      # getdown's in-place re-exec can leave stale inherited listener sockets,
      # so a request may time out even though the endpoint is up. Retry briefly.
      attempt=0
      while [ "$attempt" -lt 3 ]; do
        if curl -fsS --noproxy '*' --max-time 5 "${reload_auth[@]}" \
            -X POST "$GETDOWN_RELOAD_URL" >/dev/null 2>&1; then
          echo "getdown: plugin reload requested; active downloads will be requeued."
          reloaded=1
          break
        fi
        attempt=$((attempt + 1))
        sleep 1
      done
    fi
    if [ "$reloaded" -eq 0 ] && command -v systemctl >/dev/null 2>&1; then
      if [ "$(systemctl is-active "$GETDOWN_SERVICE" 2>/dev/null || true)" = "active" ]; then
        echo "Restarting $GETDOWN_SERVICE to load the synced yt-dlp plugins..."
        if systemctl --no-ask-password try-restart "$GETDOWN_SERVICE" 2>/dev/null; then
          echo "$GETDOWN_SERVICE restarted."
          reloaded=1
        fi
      fi
    fi
    if [ "$reloaded" -eq 0 ]; then
      echo "Could not reload $GETDOWN_SERVICE; POST $GETDOWN_RELOAD_URL or run 'sudo systemctl restart $GETDOWN_SERVICE'." >&2
    fi
  fi
fi

echo "Installed $installed package(s); skipped $skipped."

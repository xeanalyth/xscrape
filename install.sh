#!/usr/bin/env bash
# Unified xscrape installer.
#
# Installs scraper packages into a local Stash config directory or a running
# Stash Docker container, optionally installs the merged yt-dlp extractors and
# any Stash backend/UI plugins, checks (and optionally installs) runtime
# dependencies, then reloads Stash.
#
# Run with no arguments for usage.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# Local-only settings (proxy, yt-dlp paths). Optional; environment wins.
# shellcheck source=builder/local_env.sh
. "$ROOT/builder/local_env.sh"
load_local_env "$ROOT/.env.dev"

PROG="$(basename "$0")"

MODE=""
CONFIG_DIR=""
CONTAINER=""
SCRAPERS_REQUEST="all"
SCRAPERS_PATH=""
PLUGINS_PATH=""
YTDLP_ENABLED=1
YTDLP_DIRS=()
PLUGIN_SOURCES=()
INSTALL_DEPS=0
SKIP_DEPS=0
RELOAD=1
DRY_RUN=0
GRAPHQL_URL="${STASH_GRAPHQL_URL:-http://127.0.0.1:9999/graphql}"

usage() {
  cat <<EOF
Usage: $PROG (--stash-local PATH | --stash-container NAME) [options]

Install xscrape scrapers into Stash and optionally yt-dlp extractors and
Stash plugins.

Target (choose one):
  --stash-local PATH      Stash config directory on this machine; the one that
                          contains scrapers/ and plugins/ (for example
                          /data/stash/config)
  --stash-container NAME  Name of a running Stash Docker container

Scrapers:
  --scrapers LIST         Comma-separated package names, or "all" (default),
                          or "none" to skip scrapers. Manifest ids are accepted
                          too. Shared and family packages are added
                          automatically.
  --scrapers-path PATH    Override the install directory
                          (default: <target>/scrapers/xscrape)

yt-dlp extractors:
  --ytdlp                 Install the merged yt-dlp extractor package (default)
  --no-ytdlp              Skip yt-dlp extractors
  --ytdlp-dir PATH        Extractor directory to install into (repeatable;
                          default: \$XSCRAPE_YTDLP_PLUGIN_DIR or
                          ~/.config/yt-dlp/plugins)

Stash plugins:
  --stash-plugins DIR     Install Stash plugin directories from DIR
                          (repeatable; DIR may also be a single plugin)
  --plugins-path PATH     Override the Stash plugins directory
                          (default: <target>/plugins)

Runtime:
  --install-deps          Install missing runtime dependencies (container
                          targets only)
  --skip-deps             Do not check the environment for dependencies
  --graphql-url URL       Stash GraphQL endpoint
                          (default: \$STASH_GRAPHQL_URL or
                          http://127.0.0.1:9999/graphql)
  --no-reload             Do not reload Stash after installing
  --dry-run               Show what would be installed, change nothing
  -h, --help              Show this help

Examples:
  $PROG --stash-local /data/stash/config
  $PROG --stash-container stash --scrapers pornhub,kvs
  $PROG --stash-container stash --scrapers none --stash-plugins ./plugins
  $PROG --stash-container stash --no-ytdlp --skip-deps
EOF
}

die() { echo "$PROG: $*" >&2; exit 1; }

need_value() {
  [ $# -ge 2 ] && [ -n "$2" ] || die "option $1 needs a value"
}

add_csv() {
  local value=$1 item
  local -a parts
  IFS=',' read -r -a parts <<<"$value"
  for item in "${parts[@]}"; do
    item="${item#"${item%%[![:space:]]*}"}"
    item="${item%"${item##*[![:space:]]}"}"
    [ -n "$item" ] || continue
    if [ "$item" = "all" ] || [ "$item" = "none" ]; then
      SCRAPERS_REQUEST="$item"
    elif [ "$SCRAPERS_REQUEST" = "all" ] || [ "$SCRAPERS_REQUEST" = "none" ]; then
      SCRAPERS_REQUEST="$item"
    else
      SCRAPERS_REQUEST="$SCRAPERS_REQUEST,$item"
    fi
  done
}

while [ $# -gt 0 ]; do
  case "$1" in
    --stash-local)
      need_value "$@"; MODE=local; CONFIG_DIR=$2; shift 2 ;;
    --stash-local=*) MODE=local; CONFIG_DIR=${1#*=}; shift ;;
    --stash-container)
      need_value "$@"; MODE=container; CONTAINER=$2; shift 2 ;;
    --stash-container=*) MODE=container; CONTAINER=${1#*=}; shift ;;
    --scrapers)
      need_value "$@"; add_csv "$2"; shift 2 ;;
    --scrapers=*) add_csv "${1#*=}"; shift ;;
    --scrapers-path)
      need_value "$@"; SCRAPERS_PATH=$2; shift 2 ;;
    --scrapers-path=*) SCRAPERS_PATH=${1#*=}; shift ;;
    --ytdlp) YTDLP_ENABLED=1; shift ;;
    --no-ytdlp) YTDLP_ENABLED=0; shift ;;
    --ytdlp-dir)
      need_value "$@"; YTDLP_DIRS+=("$2"); shift 2 ;;
    --ytdlp-dir=*) YTDLP_DIRS+=("${1#*=}"); shift ;;
    --stash-plugins)
      need_value "$@"; PLUGIN_SOURCES+=("$2"); shift 2 ;;
    --stash-plugins=*) PLUGIN_SOURCES+=("${1#*=}"); shift ;;
    --plugins-path)
      need_value "$@"; PLUGINS_PATH=$2; shift 2 ;;
    --plugins-path=*) PLUGINS_PATH=${1#*=}; shift ;;
    --install-deps) INSTALL_DEPS=1; shift ;;
    --skip-deps) SKIP_DEPS=1; shift ;;
    --graphql-url)
      need_value "$@"; GRAPHQL_URL=$2; shift 2 ;;
    --graphql-url=*) GRAPHQL_URL=${1#*=}; shift ;;
    --no-reload) RELOAD=0; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "$PROG: unknown option: $1" >&2; echo >&2; usage >&2; exit 2 ;;
  esac
done

if [ -z "$MODE" ]; then
  echo "$PROG: choose an install target." >&2
  echo >&2
  usage >&2
  exit 2
fi

is_container() { [ "$MODE" = container ]; }

if [ "$MODE" = local ] && [ -z "$CONFIG_DIR" ]; then
  die "--stash-local needs a directory"
fi
if [ "$MODE" = container ] && [ -z "$CONTAINER" ]; then
  die "--stash-container needs a container name"
fi
command -v python3 >/dev/null 2>&1 \
  || die "python3 is required to resolve packages and install extractors"

if is_container; then
  command -v docker >/dev/null 2>&1 || die "docker is not installed"
  docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null \
    | grep -qx true || die "container '$CONTAINER' is not running"
  SCRAPERS_DIR="${SCRAPERS_PATH:-/root/.stash/scrapers/xscrape}"
  PLUGINS_DIR="${PLUGINS_PATH:-/root/.stash/plugins}"
else
  [ -d "$CONFIG_DIR" ] || die "local config directory not found: $CONFIG_DIR"
  CONFIG_DIR="$(cd "$CONFIG_DIR" && pwd)"
  SCRAPERS_DIR="${SCRAPERS_PATH:-$CONFIG_DIR/scrapers/xscrape}"
  PLUGINS_DIR="${PLUGINS_PATH:-$CONFIG_DIR/plugins}"
fi

# ---------------------------------------------------------------------------
# Target helpers
# ---------------------------------------------------------------------------

make_dir() {
  if is_container; then
    docker exec "$CONTAINER" mkdir -p "$1" >/dev/null
  else
    mkdir -p "$1"
  fi
}

copy_tree() { # source-contents dest
  if is_container; then
    docker cp "$1/." "$CONTAINER:$2" >/dev/null
  else
    mkdir -p "$2"
    cp -a "$1/." "$2/"
  fi
}

remove_tree() {
  if is_container; then
    docker exec "$CONTAINER" rm -rf "$1" >/dev/null 2>&1 || true
  else
    rm -rf "$1"
  fi
}

list_child_dirs() { # parent
  if is_container; then
    docker exec "$CONTAINER" sh -c \
      'for d in "$1"/*; do [ -d "$d" ] && printf "%s\n" "${d##*/}"; done' \
      sh "$1" 2>/dev/null || true
  else
    [ -d "$1" ] || return 0
    find "$1" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' 2>/dev/null | sort
  fi
}

list_yaml() { # directory
  if is_container; then
    docker exec "$CONTAINER" sh -c \
      'for f in "$1"/*.yml; do [ -e "$f" ] && printf "%s\n" "${f##*/}"; done' \
      sh "$1" 2>/dev/null || true
  else
    local f
    for f in "$1"/*.yml; do
      [ -e "$f" ] && printf '%s\n' "${f##*/}"
    done
  fi
}

# ---------------------------------------------------------------------------
# Dependency checks
# ---------------------------------------------------------------------------

MISSING=()

find_missing_modules() {
  if is_container; then
    docker exec -i "$CONTAINER" python3 - <<'PY' 2>/dev/null || true
import importlib.util
for name in ("requests", "lxml", "yaml", "curl_cffi"):
    try:
        found = importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        found = False
    if not found:
        print(name)
PY
  else
    python3 - <<'PY' 2>/dev/null || true
import importlib.util
for name in ("requests", "lxml", "yaml", "curl_cffi"):
    try:
        found = importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        found = False
    if not found:
        print(name)
PY
  fi
}

check_deps() {
  [ "$SKIP_DEPS" -eq 1 ] && return 0
  MISSING=()
  if is_container; then
    echo "Checking dependencies in container '$CONTAINER'..."
    docker exec "$CONTAINER" sh -c 'command -v curl >/dev/null 2>&1' \
      || MISSING+=("curl")
  else
    echo "Checking local dependencies (Stash may use its PythonToolsInstaller venv)..."
    command -v python3 >/dev/null 2>&1 || MISSING+=("python3")
  fi
  if command -v python3 >/dev/null 2>&1 || is_container; then
    local module
    while IFS= read -r module; do
      [ -n "$module" ] && MISSING+=("$module")
    done < <(find_missing_modules)
  fi
  if [ ${#MISSING[@]} -eq 0 ]; then
    echo "Dependencies OK."
    return 0
  fi
  echo "Missing: ${MISSING[*]}" >&2
  return 1
}

install_container_deps() {
  is_container || {
    echo "$PROG: --install-deps only supports --stash-container targets; install" \
         "missing modules into the Python environment Stash uses." >&2
    return 1
  }
  echo "Installing runtime dependencies in container '$CONTAINER'..."
  docker exec "$CONTAINER" sh -c \
    'command -v curl >/dev/null 2>&1 || apk add --no-cache curl' >/dev/null
  # pip itself breaks behind the container's global SOCKS proxy; clear it only
  # for the install.
  docker exec \
    -e HTTPS_PROXY= -e https_proxy= \
    -e HTTP_PROXY= -e http_proxy= \
    -e ALL_PROXY= -e all_proxy= \
    "$CONTAINER" \
    python3 -m pip install --no-cache-dir --break-system-packages curl_cffi
}

# ---------------------------------------------------------------------------
# Scraper installation
# ---------------------------------------------------------------------------

SELECTED=()
if [ "$SCRAPERS_REQUEST" != "none" ]; then
  selection=""
  if [ "$SCRAPERS_REQUEST" = "all" ]; then
    selection="$(python3 "$ROOT/builder/select_packages.py" --all)" || exit 2
  else
    IFS=',' read -r -a requested <<<"$SCRAPERS_REQUEST"
    selection="$(python3 "$ROOT/builder/select_packages.py" "${requested[@]}")" \
      || exit 2
  fi
  if [ -n "$selection" ]; then
    mapfile -t SELECTED <<<"$selection"
  fi
  [ ${#SELECTED[@]} -gt 0 ] || die "no scraper packages selected"
fi

install_package() { # directory name
  local site=$1
  local src="$ROOT/scrapers/$site"
  local dst="$SCRAPERS_DIR/$site"
  local stage file file_list name
  local -a files wanted_yml installed_yml

  files=()
  file_list="$(python3 "$ROOT/builder/select_packages.py" --files "$site")" \
    || die "$site: cannot read manifest files"
  if [ -n "$file_list" ]; then
    mapfile -t files <<<"$file_list"
  fi
  [ ${#files[@]} -gt 0 ] || die "$site: manifest lists no files"

  if [ "$DRY_RUN" -eq 1 ]; then
    echo "stash:   $site -> $dst (${#files[@]} file(s))"
    return 0
  fi

  stage="$(mktemp -d "${TMPDIR:-/tmp}/xscrape-install.XXXXXX")"
  chmod 0755 "$stage"
  for file in "${files[@]}"; do
    [ -f "$src/$file" ] || die "$site: missing packaged file $file"
    mkdir -p "$stage/$(dirname "$file")"
    cp -p "$src/$file" "$stage/$file"
    case "$file" in
      *_scraper.py) chmod 0755 "$stage/$file" ;;
      *) chmod 0644 "$stage/$file" ;;
    esac
  done
  cp -p "$src/manifest" "$stage/manifest"
  chmod 0644 "$stage/manifest"
  if [ -f "$src/README.md" ]; then
    cp -p "$src/README.md" "$stage/README.md"
    chmod 0644 "$stage/README.md"
  fi

  make_dir "$dst"
  copy_tree "$stage" "$dst"
  rm -rf "$stage"
  chmod 0755 "$dst" 2>/dev/null || true

  # Keep only the YAML files this manifest owns, so Stash never loads two
  # scrapers declaring the same URLs.
  wanted_yml=()
  for file in "${files[@]}"; do
    case "$file" in
      *.yml|*.yaml) wanted_yml+=("$(basename "$file")") ;;
    esac
  done
  installed_yml=()
  mapfile -t installed_yml < <(list_yaml "$dst")
  for name in "${installed_yml[@]}"; do
    [ -n "$name" ] || continue
    local keep=0 wanted
    for wanted in "${wanted_yml[@]}"; do
      [ "$name" = "$wanted" ] && keep=1
    done
    [ "$keep" -eq 1 ] && continue
    remove_tree "$dst/$name"
  done

  # Remove case-variant directories left by older installs: Stash would load
  # both copies and register duplicate actions.
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    [ "${name,,}" = "${site,,}" ] || continue
    [ "$name" = "$site" ] && continue
    remove_tree "$SCRAPERS_DIR/$name"
    echo "  removed duplicate directory: $name" >&2
  done < <(list_child_dirs "$SCRAPERS_DIR")

  echo "stash:   $site"
}

# ---------------------------------------------------------------------------
# Stash plugin installation
# ---------------------------------------------------------------------------

install_plugins() {
  local source plugin src dst
  local installed=0
  for source in "${PLUGIN_SOURCES[@]}"; do
    [ -d "$source" ] || die "plugin directory not found: $source"
    # Accept either a collection of plugins or a single plugin directory.
    if [ -f "$source/plugin.yml" ] || compgen -G "$source/*.py" >/dev/null; then
      plugin="$(basename "$(cd "$source" && pwd)")"
      src=$source
      dst="$PLUGINS_DIR/$plugin"
      if [ "$DRY_RUN" -eq 1 ]; then
        echo "plugin:  $plugin -> $dst"
      else
        make_dir "$dst"
        copy_tree "$src" "$dst"
        echo "plugin:  $plugin"
      fi
      installed=$((installed + 1))
      continue
    fi
    for src in "$source"/*/; do
      [ -d "$src" ] || continue
      plugin="$(basename "$src")"
      dst="$PLUGINS_DIR/$plugin"
      if [ "$DRY_RUN" -eq 1 ]; then
        echo "plugin:  $plugin -> $dst"
      else
        make_dir "$dst"
        copy_tree "${src%/}" "$dst"
        echo "plugin:  $plugin"
      fi
      installed=$((installed + 1))
    done
  done
  [ "$installed" -gt 0 ] || echo "No Stash plugins found in: ${PLUGIN_SOURCES[*]}" >&2
}

# ---------------------------------------------------------------------------
# Reload
# ---------------------------------------------------------------------------

reload_stash() { # mutation-name
  local mutation=$1
  [ "$RELOAD" -eq 1 ] && [ "$DRY_RUN" -eq 0 ] || return 0
  if ! command -v curl >/dev/null 2>&1; then
    echo "curl not found; run mutation { $mutation } manually." >&2
    return 0
  fi
  if curl -fsS --max-time 20 -X POST "$GRAPHQL_URL" \
      -H 'Content-Type: application/json' \
      -d "{\"query\":\"mutation { $mutation }\"}" >/dev/null; then
    echo "Stash $mutation done."
  else
    echo "Stash reload failed ($GRAPHQL_URL); run mutation { $mutation } manually." >&2
  fi
}

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

check_deps || {
  if [ "$INSTALL_DEPS" -eq 1 ]; then
    install_container_deps || true
    check_deps || true
  else
    echo "Continuing; use --install-deps (container) or install the missing" \
         "modules in Stash's Python environment." >&2
  fi
}

if [ ${#SELECTED[@]} -gt 0 ]; then
  echo "Installing ${#SELECTED[@]} package(s) into $SCRAPERS_DIR"
  for site in "${SELECTED[@]}"; do
    install_package "$site"
  done
  reload_stash reloadScrapers
fi

if [ "$YTDLP_ENABLED" -eq 1 ]; then
  if [ ${#YTDLP_DIRS[@]} -eq 0 ]; then
    YTDLP_DIRS=("${XSCRAPE_YTDLP_PLUGIN_DIR:-$HOME/.config/yt-dlp/plugins}")
  fi
  ytdlp_args=(--source "$ROOT/scrapers" --no-user)
  for dir in "${YTDLP_DIRS[@]}"; do
    ytdlp_args+=(--target "$dir")
  done
  if [ "$DRY_RUN" -eq 1 ]; then
    python3 "$ROOT/install_ytdlp_plugins.py" "${ytdlp_args[@]}" --dry-run
  else
    python3 "$ROOT/install_ytdlp_plugins.py" "${ytdlp_args[@]}"
  fi
fi

if [ ${#PLUGIN_SOURCES[@]} -gt 0 ]; then
  install_plugins
  reload_stash reloadPlugins
fi

if [ "$DRY_RUN" -eq 1 ]; then
  echo "Dry run complete; nothing was changed."
elif [ ${#SELECTED[@]} -eq 0 ] && [ "$YTDLP_ENABLED" -eq 0 ] \
    && [ ${#PLUGIN_SOURCES[@]} -eq 0 ]; then
  echo "Nothing selected; use --scrapers, --ytdlp or --stash-plugins." >&2
fi

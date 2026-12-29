#!/usr/bin/env bash
# Unified xscrape installer.
#
# Installs scraper packages into a local Stash config directory or a running
# Stash Docker container, optionally installs the merged yt-dlp extractors,
# checks (and optionally installs) runtime dependencies, then reloads Stash.
#
# Run with no arguments for usage.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

# Local-only settings (proxy, yt-dlp paths). Optional; environment wins.
# shellcheck source=tools/local_env.sh
. "$ROOT/tools/local_env.sh"
load_local_env "$ROOT/.env.dev"

PROG="$(basename "$0")"

MODE=""
NO_STASH=0
CONFIG_DIR=""
CONTAINER=""
SCRAPERS_REQUEST="all"
SCRAPERS_GIVEN=0
SCRAPERS_PATH=""
YTDLP_ENABLED=1
YTDLP_DIRS=()
INSTALL_DEPS=0
SKIP_DEPS=0
LIST=0
RELOAD=1
DRY_RUN=0
GRAPHQL_URL="${STASH_GRAPHQL_URL:-http://127.0.0.1:9999/graphql}"

usage() {
  cat <<EOF
Usage: $PROG [--stash-local PATH | --stash-container NAME] [options]

Install yt-dlp extractors, and optionally xscrape scrapers into Stash.
With no Stash target, only the extractors are installed.

Target (optional):
  --stash-local PATH      Stash config directory on this machine; the one that
                          contains scrapers/ (for example /data/stash/config)
  --stash-container NAME  Name of a running Stash Docker container
  --no-stash              Install only yt-dlp extractors (the default when
                          no Stash target is given)

Scrapers:
  --scrapers LIST         Comma-separated package names, or "all" (default),
                          or "none" to skip scrapers. Manifest ids are accepted
                          too. Shared and family packages are added
                          automatically.
  --scrapers-path PATH    Override the install directory
                          (default: <target>/scrapers/xscrape)
  --list                  List every scraper package and whether it ships
                          yt-dlp extractors, then exit

When a package manifest lists superseded community scrapers or older xscrape
packages, the installer moves matching installed scrapers out of the scrapers
tree into <target>/scrapers-disabled/ before reloading Stash.

yt-dlp extractors:
  --ytdlp                 Install the merged yt-dlp extractor package (default)
  --no-ytdlp              Skip yt-dlp extractors
  --ytdlp-dir PATH        Extractor directory to install into (repeatable;
                          default: \$XSCRAPE_YTDLP_PLUGIN_DIR or
                          ~/.config/yt-dlp/plugins)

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
  $PROG
  $PROG --stash-local /data/stash/config
  $PROG --stash-container stash --scrapers pornhub,kvs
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

ARG_COUNT=$#

while [ $# -gt 0 ]; do
  case "$1" in
    --stash-local)
      need_value "$@"; MODE=local; CONFIG_DIR=$2; shift 2 ;;
    --stash-local=*) MODE=local; CONFIG_DIR=${1#*=}; shift ;;
    --stash-container)
      need_value "$@"; MODE=container; CONTAINER=$2; shift 2 ;;
    --stash-container=*) MODE=container; CONTAINER=${1#*=}; shift ;;
    --scrapers)
      need_value "$@"; SCRAPERS_GIVEN=1; add_csv "$2"; shift 2 ;;
    --scrapers=*) SCRAPERS_GIVEN=1; add_csv "${1#*=}"; shift ;;
    --scrapers-path)
      need_value "$@"; SCRAPERS_PATH=$2; shift 2 ;;
    --scrapers-path=*) SCRAPERS_PATH=${1#*=}; shift ;;
    --ytdlp) YTDLP_ENABLED=1; shift ;;
    --no-ytdlp) YTDLP_ENABLED=0; shift ;;
    --ytdlp-dir)
      need_value "$@"; YTDLP_DIRS+=("$2"); shift 2 ;;
    --ytdlp-dir=*) YTDLP_DIRS+=("${1#*=}"); shift ;;
    --no-stash) NO_STASH=1; shift ;;
    --list) LIST=1; shift ;;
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

if [ "$LIST" -eq 1 ]; then
  printf '%-24s %s\n' "PACKAGE" "EXTRACTOR"
  with_extractors=0
  total=0
  while IFS=$'\t' read -r name flag; do
    [ -n "$name" ] || continue
    total=$((total + 1))
    case "$flag" in
      yes) label=yes; with_extractors=$((with_extractors + 1)) ;;
      *) label=- ;;
    esac
    printf '%-24s %s\n' "$name" "$label"
  done < <(python3 "$ROOT/tools/select_packages.py" --list)
  echo
  echo "$total package(s), $with_extractors with yt-dlp extractors."
  exit 0
fi

# ---------------------------------------------------------------------------
# yt-dlp extractors
# ---------------------------------------------------------------------------

install_extractors() {
  local dir
  local -a ytdlp_args
  if [ ${#YTDLP_DIRS[@]} -eq 0 ]; then
    YTDLP_DIRS=("${XSCRAPE_YTDLP_PLUGIN_DIR:-$HOME/.config/yt-dlp/plugins}")
  fi
  ytdlp_args=(--source "$ROOT/scrapers" --no-user)
  for dir in "${YTDLP_DIRS[@]}"; do
    ytdlp_args+=(--target "$dir")
  done
  if [ "$DRY_RUN" -eq 1 ]; then
    python3 "$ROOT/tools/install_ytdlp_plugins.py" "${ytdlp_args[@]}" --dry-run
  else
    python3 "$ROOT/tools/install_ytdlp_plugins.py" "${ytdlp_args[@]}"
  fi
}

if [ "$NO_STASH" -eq 0 ] && [ -z "$MODE" ]; then
  if [ "$ARG_COUNT" -eq 0 ]; then
    echo "$PROG: choose an install target, or pass --no-stash for extractors only." >&2
    echo >&2
    usage >&2
    exit 2
  fi
  NO_STASH=1
fi

if [ "$NO_STASH" -eq 1 ]; then
  [ "$YTDLP_ENABLED" -eq 1 ] \
    || die "--no-stash installs extractors only; do not combine with --no-ytdlp"
  [ -z "$MODE" ] \
    || die "--no-stash cannot be combined with --stash-local/--stash-container"
  [ "$SCRAPERS_GIVEN" -eq 0 ] \
    || die "--no-stash cannot be combined with --scrapers"
  [ -z "$SCRAPERS_PATH" ] \
    || die "--no-stash cannot be combined with --scrapers-path"
  [ "$INSTALL_DEPS" -eq 0 ] \
    || die "--no-stash has no Stash environment to install dependencies into"
  command -v python3 >/dev/null 2>&1 \
    || die "python3 is required to install extractors"
  install_extractors
  if [ "$DRY_RUN" -eq 1 ]; then
    echo "Dry run complete; nothing was changed."
  fi
  exit 0
fi

if [ -z "$MODE" ]; then
  die "choose --stash-local or --stash-container"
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
else
  [ -d "$CONFIG_DIR" ] || die "local config directory not found: $CONFIG_DIR"
  CONFIG_DIR="$(cd "$CONFIG_DIR" && pwd)"
  SCRAPERS_DIR="${SCRAPERS_PATH:-$CONFIG_DIR/scrapers/xscrape}"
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

path_exists() { # path
  if is_container; then
    docker exec "$CONTAINER" test -e "$1" >/dev/null 2>&1
  else
    [ -e "$1" ]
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

list_yaml_paths() { # parent: "<package>/<file>.yml" for every installed YAML
  if is_container; then
    docker exec "$CONTAINER" sh -c '
      for d in "$1"/*; do
        [ -d "$d" ] || continue
        for f in "$d"/*.yml; do
          [ -e "$f" ] || continue
          rel=${f#"$1"/}
          printf "%s\n" "$rel"
        done
      done' sh "$1" 2>/dev/null || true
  else
    [ -d "$1" ] || return 0
    find "$1" -mindepth 2 -maxdepth 2 -type f -name '*.yml' -printf '%P\n' 2>/dev/null |
      sort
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
  # Only install the modules the runtime is actually missing, so an image that
  # already ships requests/lxml keeps its pinned versions.
  local modules=()
  local module
  while IFS= read -r module; do
    [ -z "$module" ] && continue
    case "$module" in
      yaml) modules+=("PyYAML") ;;
      *) modules+=("$module") ;;
    esac
  done < <(find_missing_modules)
  if [ ${#modules[@]} -eq 0 ]; then
    echo "Python modules OK."
    return 0
  fi
  echo "Installing Python modules: ${modules[*]}"
  # pip itself breaks behind the container's global SOCKS proxy; clear it only
  # for the install.
  docker exec \
    -e HTTPS_PROXY= -e https_proxy= \
    -e HTTP_PROXY= -e http_proxy= \
    -e ALL_PROXY= -e all_proxy= \
    "$CONTAINER" \
    python3 -m pip install --no-cache-dir --break-system-packages "${modules[@]}"
}

# ---------------------------------------------------------------------------
# Scraper installation
# ---------------------------------------------------------------------------

SELECTED=()
DISABLE_COMMUNITY=()
DISABLE_XSCRAPE=()
if [ "$SCRAPERS_REQUEST" != "none" ]; then
  selection=""
  if [ "$SCRAPERS_REQUEST" = "all" ]; then
    selection="$(python3 "$ROOT/tools/select_packages.py" --all)" || exit 2
  else
    IFS=',' read -r -a requested <<<"$SCRAPERS_REQUEST"
    selection="$(python3 "$ROOT/tools/select_packages.py" "${requested[@]}")" \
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
  local id dst stage file file_list name rel
  local -a files wanted_yml installed_yml installed_ymls

  # Stash's package manager addresses an installed package by its manifest id
  # (Store.packageDir), so the install directory must match that id. Manifest
  # ids are lowercase and equal the repository directory. The YAML filename
  # still determines the Stash scraper id.
  id="$(python3 "$ROOT/tools/select_packages.py" --id "$site")" \
    || die "$site: cannot read manifest id"
  [ -n "$id" ] || die "$site: manifest has no id"
  dst="$SCRAPERS_DIR/$id"

  files=()
  file_list="$(python3 "$ROOT/tools/select_packages.py" --files "$site")" \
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

  # A package id should equal its repository directory, but drop a diverging
  # directory left by an older install so Stash does not load the same YAML
  # twice.
  if [ "$site" != "$id" ] && path_exists "$SCRAPERS_DIR/$site"; then
    remove_tree "$SCRAPERS_DIR/$site"
    echo "  removed renamed directory: $site" >&2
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

  # Remove case-variant directories left by older installs (including the
  # historical CamelCase layout): Stash would load both copies and register
  # duplicate actions.
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    [ "${name,,}" = "${id,,}" ] || continue
    [ "$name" = "$id" ] && continue
    remove_tree "$SCRAPERS_DIR/$name"
    echo "  removed case-variant directory: $name" >&2
  done < <(list_child_dirs "$SCRAPERS_DIR")

  # Remove a directory left by an older id whose name is not a case variant
  # (for example yousex was once installed as YouSexMe). The YAML filename is
  # the Stash scraper id, so another directory owning one of this package's
  # YAML files would register duplicate actions.
  mapfile -t installed_ymls < <(list_yaml_paths "$SCRAPERS_DIR")
  for rel in "${installed_ymls[@]}"; do
    name="${rel%%/*}"
    file="${rel#*/}"
    [ "$name" = "$id" ] && continue
    for wanted in "${wanted_yml[@]}"; do
      [ "$file" = "$wanted" ] || continue
      remove_tree "$SCRAPERS_DIR/$name"
      echo "  removed stale directory: $name" >&2
      break
    done
  done

  echo "stash:   $site"
}

# ---------------------------------------------------------------------------
# Disable superseded community and xscrape scrapers
# ---------------------------------------------------------------------------

disable_superseded() {
  [ ${#DISABLE_COMMUNITY[@]} -gt 0 ] || [ ${#DISABLE_XSCRAPE[@]} -gt 0 ] \
    || return 0
  local scrapers_root disabled_dir arg
  scrapers_root="$(dirname "$SCRAPERS_DIR")"
  disabled_dir="${XSCRAPE_DISABLED_DIR:-$(dirname "$scrapers_root")/scrapers-disabled}"
  local -a args=(--scrapers-root "$scrapers_root" --disabled-dir "$disabled_dir")
  for arg in "${DISABLE_COMMUNITY[@]}"; do
    args+=(--community "$arg")
  done
  for arg in "${DISABLE_XSCRAPE[@]}"; do
    args+=(--xscrape "$arg")
  done
  [ "$DRY_RUN" -eq 1 ] && args+=(--dry-run)
  if is_container; then
    docker exec -i "$CONTAINER" python3 - "${args[@]}" \
      < "$ROOT/tools/disable_scrapers.py"
  else
    python3 "$ROOT/tools/disable_scrapers.py" "${args[@]}"
  fi
}

# ---------------------------------------------------------------------------
# Container payload deployment
# ---------------------------------------------------------------------------

deploy_container_bundle() {
  local stage container_stage disabled_dir status
  stage="$(mktemp -d "${TMPDIR:-/tmp}/xscrape-container.XXXXXX")"
  chmod 0755 "$stage"
  printf '%s\n' "${SELECTED[@]}" > "$stage/selected.txt"
  if ! python3 "$ROOT/tools/install_container_payload.py" prepare \
      --root "$ROOT" --stage "$stage" --selected "$stage/selected.txt"; then
    rm -rf "$stage"
    return 1
  fi
  rm -f "$stage/selected.txt"

  # Copy the whole staged payload into one temporary directory in the
  # container, then run the installer there. This avoids several docker calls
  # per scraper package.
  container_stage="/tmp/xscrape-install.$(date +%s).$$.$RANDOM"
  if ! docker cp "$stage" "$CONTAINER:$container_stage" >/dev/null; then
    rm -rf "$stage"
    return 1
  fi
  rm -rf "$stage"

  disabled_dir="${XSCRAPE_DISABLED_DIR:-$(dirname "$(dirname "$SCRAPERS_DIR")")/scrapers-disabled}"
  status=0
  docker exec "$CONTAINER" python3 \
    "$container_stage/tools/install_container_payload.py" apply \
    --stage "$container_stage" \
    --scrapers-dir "$SCRAPERS_DIR" \
    --disabled-dir "$disabled_dir" || status=$?
  docker exec "$CONTAINER" rm -rf "$container_stage" >/dev/null 2>&1 || true
  return "$status"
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
  if is_container && [ "$DRY_RUN" -eq 0 ]; then
    deploy_container_bundle || exit $?
  else
    for site in "${SELECTED[@]}"; do
      while IFS=$'\t' read -r kind name; do
        [ -n "$kind" ] && [ -n "$name" ] || continue
        case "$kind" in
          community) DISABLE_COMMUNITY+=("$name") ;;
          xscrape) DISABLE_XSCRAPE+=("$name") ;;
        esac
      done < <(python3 "$ROOT/tools/select_packages.py" \
        --disable-targets "$site") || exit 2
      install_package "$site"
    done
    disable_superseded
  fi
  reload_stash reloadScrapers
fi

if [ "$YTDLP_ENABLED" -eq 1 ]; then
  install_extractors
fi

if [ "$DRY_RUN" -eq 1 ]; then
  echo "Dry run complete; nothing was changed."
elif [ ${#SELECTED[@]} -eq 0 ] && [ "$YTDLP_ENABLED" -eq 0 ]; then
  echo "Nothing selected; use --scrapers or --ytdlp." >&2
fi

# Scraper Development Guidelines

## Network access

This machine is in Australia. Several adult sites geo-block, age-gate, or return
different content to Australian IPs.

- Use the configured proxy for external network calls and live scraper tests by
  default.
- Honour the standard proxy environment variables (`HTTPS_PROXY`, `HTTP_PROXY`,
  `ALL_PROXY`, and their lowercase forms) in scraper code.
- Support a site-specific override such as `<SITE>_PROXY` where practical.
- Do not hard-code proxy credentials or addresses in source files.
- If a site works only through the proxy, document that in the package README or
  manifest notes.
- When testing from the shell, set the proxy environment variables for the
  command rather than bypassing them.

### No-proxy hosts and networks

These must bypass the proxy:

- `localhost`, `127.0.0.1`, `::1`
- Anything on `10.10.x.x` (`10.10.0.0/16`)
- `flaresolverr`
- `jellyfin`

For example:

```sh
NO_PROXY="localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin"
no_proxy="$NO_PROXY"
```

## Committing changes

Commit every code, YAML, manifest, test, tool and documentation update before
finishing a task. Do not leave working-tree edits for a later session. Run the
test suite and manifest/build checks first, then include the changes in a
commit with a descriptive message. The working tree should be clean afterwards
apart from ignored local artifacts such as `logs/`, `dist/` and caches.

### Documentation hygiene

Committed documentation is public. Keep it free of:

- local daemon, reference-tree, host path and service endpoint details — these
  belong in `docs/LOCAL-ENVIRONMENT.md`, which is gitignored;
- URLs to particular pages on adult sites. Use the site's URL shape with
  placeholders, for example `<site>/videos/<id>/<slug>`, instead of a real
  scene, movie or performer page.

`docs/BACKLOG.md` and `docs/BACKLOG-ARCHIVE.md` are working documents and are
gitignored. When an item is complete, sanitise the public-facing summary and
record it in `CHANGELOG.md`; do not commit the raw backlog.

## Repository layout

Run all commands from the repository root.

- `scrapers/_xscrape_shared/xscrape_common/` — shared runtime, parsing and
  Stash protocol helpers. It builds as the `xscrape-common` distribution
  (`pyproject.toml`, requires Python >= 3.9).
- `scrapers/_xscrape_shared/search_images_scraper.py` — `sceneByName` wrapper
  that strips `image`/`images` from search results, documented in
  `scrapers/_xscrape_shared/SEARCH_HELPER.md`. Script YAMLs reference it as
  `../_xscrape_shared/search_images_scraper.py`, which works because packages
  install as siblings.
- `scrapers/<site>/` — one scraper package per site. A package normally
  contains a `manifest`, one or more Stash YAML files, a `*_scraper.py`, a
  `README.md`, `tests/`, and optionally `yt_dlp_plugins/`. The layout follows
  the community `scrapers-repo-template`.
- `install-scrapers.sh`, `install-plugins.sh`, `stash-container-setup.sh` and
  `install_ytdlp_plugins.py` — the public installers, kept at the repository
  root so a checkout has obvious entry points.
- `builder/build_site.sh` — builds the GitHub Pages artifact
  (`_site/main/index.yml` plus zips, and a legacy `_site/index.yml`) through
  `builder/build_release.py --site`.
- `plugins/` — Stash backend/UI plugins, installed by `install-plugins.sh`.
- `builder/` — build, release, test, benchmark and live-test tooling, plus
  `packages.toml`, `live_targets.toml` and its own tests. Developer-only.
- `.local/` — gitignored, host-specific helpers such as the yt-dlp daemon
  reload hook and the scraper log collector. Nothing here is committed or
  released.
- `docs/` — feature and classification documentation.
- `disabled/`, `*-legacy/`, `.community-backup/`, `logs/` and `dist/` are local
  reference/output directories and are not deployed or released.

### Script scraper CLI convention

Every script scraper must accept the explicit Stash form
`--stash <camelCaseOperation>`, for example `--stash sceneByURL`, and read the
JSON fragment from stdin. Its YAML must pass `--stash` and the operation as
separate arguments:

```yaml
sceneByURL:
  - action: script
    script:
      - python3
      - my_scraper.py
      - --stash
      - sceneByURL
```

Do not use py_common's kebab-case `scraper_args()` operations such as
`scene-by-url` in package YAMLs. All scene script scrapers must support
`--stash sceneByURL`; `scrapers/_xscrape_shared/tests/test_stash_cli_conventions.py`
enforces both rules across every installed package.

Package manifests drive builds and installs. Publishing exclusions, family
packages and site-to-family mappings are configured in `builder/packages.toml`.
Do not add release-excluded packages to a release by hand.

## Community scraper adoption

This is a standing order: when triage finds an error that comes from a
community scraper, do not patch the community copy. Record the failure in
`docs/BACKLOG.md` and adopt the scraper as an xscrape package.

An adoption is a rewrite into the xscrape fold, not a copy:

- If the community scraper is a YAML/XPath parser, rewrite it as a script
  scraper that follows the `--stash <camelCaseOperation>` convention above.
  Adopted YAML scrapers do not get carried over as YAML.
- Support every Stash feature the site can actually provide: scene by URL,
  name, fragment and query-fragment; performer by URL, name and fragment; studio
  and tag lookups; group/gallery actions where the site exposes them. Return
  `{}` on a fragment miss rather than `null`, which panics `scrapeSingleScene`.
- Bring it fully into xscrape: package directory, `manifest`, `README.md`,
  `tests/`, shared `xscrape_common` helpers (including
  `normalise_tag_list`), server-specific tolerances (proxy, FlareSolverr,
  impersonation) where needed, and `builder/live_targets.toml` coverage.
- Move the community copy out of the scrapers tree (for example to
  `.community-backup/`) and reload the scraper index, so only one scraper
  answers for the site.

For media, add a dedicated yt-dlp plugin when the content is free rather than
paid or behind a paywall, unless a bundled yt-dlp extractor already covers the
site. If a bundled extractor covers it, test it against a real URL first: when
it works, rely on it; when it fails, adopt it too as a local plugin and record
the upstream snapshot in the package README.

Not everything unsupported is backlog work. If a site's media is paid or behind
a membership, or Stash has no action the site can satisfy, record the limitation
in the package manifest description/README (the manifest description feeds the
Notes column in `docs/SUPPORTED-FEATURES.md`) and move on. Do not keep a backlog
entry for a permanent limitation such as "no extractor because the video is
paywalled".

## Development environment

- This host is in Australia and is also the Docker host for Stash. The local
  Stash instance **is** the development instance; there is no separate staging
  or dev container.
- Stash runs as the Docker container `stash`
  (`stashapp/stash:latest`) on `10.10.10.6:9999`.
- Stash mounts `/data/stash/config` at `/root/.stash` in the container.
  Scrapers live under `/data/stash/config/scrapers/xscrape/` on the host,
  which is `/root/.stash/scrapers/xscrape/` inside the container.
  The scrapers stay on the mounted config volume and survive container/image
  updates.
- Stash plugins live under `/data/stash/plugins` on the host.
- Host-specific paths, the local yt-dlp plugin daemon, the local downloader and
  any reference trees are documented in `docs/LOCAL-ENVIRONMENT.md`. That file
  is local-only and gitignored. Never add its host names, daemon names or paths
  to committed documentation.
- CI uses Python 3.13. The shared package declares compatibility with
  Python >= 3.9, so avoid newer-only syntax in shipped code unless the minimum
  version is raised.
- Test dependencies are `pytest`, `PyYAML`, `requests`, `lxml`, `curl_cffi`,
  `fastbencode` and `yt-dlp`.
- `.env.dev` holds local development tokens/fixtures and optional host
  integration settings. It is gitignored; never commit real values. Use
  `.env.example` as the template.

## Deploying development builds

Development builds are deployed directly from the working tree. Nothing is
built, versioned, tagged or uploaded for a dev deployment — whatever is on
disk (including uncommitted and untracked files) is what Stash receives.

### Full deployment

From the repository root:

```sh
NO_PROXY="localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin" \
no_proxy="$NO_PROXY" ./install-scrapers.sh
```

`install-scrapers.sh` installs **all** packages (there is no per-site filter)
and performs three steps:

1. Merges every package's `yt_dlp_plugins/` into one plugin package
   (`xscrape/yt_dlp_plugins`) in the target plugin directory and removes the
   per-site plugin directories left by earlier installs (excluding
   `__pycache__` and `*.swp`). The target is the standard user directory, or
   `XSCRAPE_YTDLP_PLUGIN_DIR` from the gitignored local env file when set.
2. Copies the Stash YAML, `*_scraper.py`, README (if already present), and the
   `manifest` into `/data/stash/config/scrapers/xscrape/<site>/`. For
   `_xscrape_shared`, the `xscrape_common/` subtree is synced as well.
3. Calls `mutation { reloadScrapers }` on the Stash GraphQL endpoint.

Reloading a long-running local daemon after a plugin sync is deliberately not
part of this script. Hosts that need it use a local-only post-install step, so
public checkouts have no daemon-specific behaviour.

The script skips `.*`, `__pycache__`, `*-legacy` and `torrent`.
`kvs` is special-cased to sync every YAML in that package. Other packages use
`<site>.yml`, and any other installed YAML variant is removed so Stash does not
load two scrapers for the same URLs.

The script-based scrapers inherit Stash's proxy environment. Do not launch them
through `/usr/bin/env -u HTTPS_PROXY...`; they honour
`HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` (and lowercase forms) and use `curl` or
`urllib` for proxied requests.

The script installs each package under its repository directory name (currently
all lowercase, for example `pornhub`) and removes any case-variant directory
left by an older deploy, so Stash does not load the same scraper twice. If the
host path is not writable, it falls back to `docker cp` into the running
container.

Overridable variables:

| Variable | Default |
| --- | --- |
| `XSCRAPE_YTDLP_PLUGIN_DIR` | `~/.config/yt-dlp/plugins` |
| `STASH_SCRAPERS` | `/data/stash/config/scrapers/xscrape` |
| `STASH_GRAPHQL_URL` | `http://10.10.10.6:9999/graphql` |
| `STASH_CONTAINER` | `stash` |
| `STASH_CONTAINER_SCRAPERS` | `/root/.stash/scrapers/xscrape` |

A successful run ends with `Installed N package(s); skipped 0.` and
`Stash scraper index reloaded.`

### Verifying a deployment

```sh
# Files should match the working tree (directory names are lowercase)
cmp scrapers/pornhub/pornhub_scraper.py \
  /data/stash/config/scrapers/xscrape/pornhub/pornhub_scraper.py

# Check for scraper/reload errors after the reload
docker logs --since 10m stash 2>&1 | grep -iE 'scraper|reload|error|panic'
```

`install-scrapers.sh` also deploys `scrapers/_xscrape_shared/` and the
`scrapers/_xscrape_*` family packages. Shared top-level files go through the
normal package loop, and `xscrape_common/` is synced separately without deleting
unrelated files. Family packages such as `scrapers/_xscrape_aylo/` have every
top-level `.py` module copied because site packages import them directly. Site
scripts reach both through `../_xscrape_shared/` and `../_xscrape_aylo/`,
matching the published package layout.

### Stash plugins

Install backend/UI plugins from `plugins/` into the `stash` container and
reload them:

```sh
./install-plugins.sh
```

This copies each plugin directory to `/root/.stash/plugins/<name>` with
`docker cp` and calls `mutation { reloadPlugins }` on the same GraphQL
endpoint.

### yt-dlp plugins

`install-scrapers.sh` syncs yt-dlp plugins into the standard user plugin
directory, or into `XSCRAPE_YTDLP_PLUGIN_DIR` when the gitignored local env
file sets one. To install them without touching Stash:

```sh
python3 install_ytdlp_plugins.py
```

The default target is one merged plugin package,
`~/.config/yt-dlp/plugins/xscrape/yt_dlp_plugins`, built from every package's
`yt_dlp_plugins/` tree. Pass `--target` to install somewhere else. The
installer also removes the per-site `<package>/yt_dlp_plugins` directories that
earlier versions created. Reloading a long-running daemon is a local-only step,
not part of the public installer.

### Container runtime dependencies

After a Stash container/image update, rerun:

```sh
./stash-container-setup.sh [container-name]
```

This installs `curl` and `curl_cffi` inside the container and reloads
scrapers. The script deliberately clears proxy environment variables for the
`pip` install, because the container's global SOCKS proxy otherwise breaks
`pip` itself. The package index is reachable directly.

## Testing and validation

Run the full test suite from the repository root:

```sh
./builder/test.sh          # picks a Python with the test dependencies
python -m pytest -q
```

Validate that all package manifests and zips build correctly without
publishing:

```sh
python builder/build_release.py --all --dry-run --output /tmp/xscrape-dist
```

Manifest `version` values are compact UTC timestamps (`YYYYMMDD.HHMMSS`) and
must match the manifest's `date` (`YYYY-MM-DD HH:MM:SS`). Stash compares `date`
to decide whether a package is upgradable. A `content_hash` field holds the
SHA-256 over the manifest's `files`; the bump tool changes it, `version` and
`date` together only when a packaged file changes. After changing a packaged
file, run `python3 builder/bump_manifest_versions.py` (or `--check` to verify
without writing), then `python3 builder/build_release.py --check`. The bump tool
also covers release-excluded packages that the builder skips.

### Daily live tests

Every package is tested daily against real sites. The harness invokes the
installed Stash scraper through GraphQL and the local yt-dlp extractor with
`--simulate`, using real scene/performer URLs from the Stash library first and
curated fallbacks in `builder/live_targets.toml` second. `kvs` is tested per site
YAML.

```sh
# Full run (cron uses this wrapper)
builder/daily_plugin_tests.sh

# Target resolution only
python3 builder/live_plugin_tests.py --dry-run
```

Results go to `logs/live-tests/<timestamp>/` (`results.jsonl`, `summary.md`,
`status.json`), with `logs/live-tests/latest` pointing at the newest run. Cron
runs it daily at 04:17 under `flock`. See `docs/LIVE-TEST-PLAN.md` for target
selection, triage and maintenance, and `docs/BACKLOG.md` for the
current failure triage and capability backlog.

Record any enhancement, non-urgent fix or deferred cleanup discovered during
triage in `docs/BACKLOG.md` before moving on, so it is not lost
between runs. A failure that comes from a community scraper is adopted as an
xscrape package rather than patched; see
[Community scraper adoption](#community-scraper-adoption). Permanent
limitations (paywalled media, a feature the site cannot provide) are recorded
in the package notes and `docs/SUPPORTED-FEATURES.md`, not in the backlog.

The summary also flags community scraper YAMLs that share a filename stem with
an xscrape package. Those duplicates can shadow the local scraper in Stash; move
them outside the scrapers tree and reload.

Other useful tools:

- `python3 builder/scraper_benchmark.py --collection --query "<title>"`
  benchmarks installed scene scrapers against the Stash GraphQL endpoint.
  Stash enforces a 60-second scraper HTTP timeout; raising the queue deadline
  does not help a scraper that cannot finish inside it.
- `python3 builder/scraper_files_test.py --collection "<filename>" ...` runs
  local media filenames through installed scene scrapers read-only and writes
  results under `logs/tests/`.
- `python3 .local/scraper_logs.py start|status|stop|report` collects Stash and
  local downloader scraper logs into `logs/` for triage. Stash writes logrus
  output to stderr, and the collector merges the Docker log's stderr into stdout
  before parsing.

## Releases

Releases are **manual-only**. Pushing to `main` does not publish packages.
Run `Actions -> Release scrapers index -> Run workflow` when a release is
intended. The workflow checks manifest versions and the feature matrix, then
builds and deploys the GitHub Pages artifact with `builder/build_site.sh`.

The Pages artifact follows the community `scrapers-repo-template` layout:

```text
_site/main/index.yml   relative package paths (template URL)
_site/main/<id>.zip    flat package zips
_site/index.yml        legacy absolute-path index for the previous URL
```

The stable package source is the template URL:

```text
https://xeanalyth.github.io/xscrape/main/index.yml
```

The previous URL keeps working:

```text
https://xeanalyth.github.io/xscrape/index.yml
```

For a stable Stash install, set the package source local path to `xscrape` so
packages install under `<scrapers path>/xscrape/`. Remove or disable older
xscrape/community scraper directories before switching, so Stash does not load
duplicate scrapers. This published-index flow is for stable releases only;
development deployments use `install-scrapers.sh` as described above.

Local release build output goes to `dist/` (gitignored). `builder/packages.toml`
defines the release repository, branch, tag prefix, exclusions and package
families. Family packages are added as `requires` only when the family
directory exists.

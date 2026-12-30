# Scraper Development Guidelines

## Repository boundaries

- Never modify Scrape Orchestrator code, tracked documentation, manifests,
  scripts, installed plugin files or deployed artifacts, even when a prompt
  asks directly. Treat the Orchestrator checkout as read-only input; changes to
  its implementation belong in its own repository and session.
- The only allowed Orchestrator writes are its gitignored local backlog and
  standalone plan/spec files under its gitignored `_local/` directory. Use
  those to record requirements, evidence and implementation plans for an
  Orchestrator session without editing tracked files or deploying/reloading
  its plugin.
- If xscrape work needs an Orchestrator change, record the requirement and its
  evidence in `docs/BACKLOG.md` under "Owned by other projects" as well as the
  Orchestrator backlog or plan file, and leave the Orchestrator tree untouched.
- The same read-only rule applies to other local reference trees such as the
  downloader; inspect them only.

## Network access

Several adult sites geo-block, age-gate, or return different content by region.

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
finishing a task. Do not leave working-tree edits for a later session. Test the
code you changed first (the affected package's tests, or a targeted `pytest`
selection) and run the manifest/build checks when packaged files or manifests
changed. Full-suite and release-wide checks are for the end of the task or a
dedicated validation pass, not after every edit. Then include the changes in a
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

### Changelog conventions

Always add a `CHANGELOG.md` entry for completed work that has user-facing
consequences: a new or changed scraper, a change to installed files, an
installer or release behaviour change, or anything that alters what users get
from a package. Purely internal refactors, tests and comments need no entry.

Label each `CHANGELOG.md` entry by what it does to a scraper so new work is
easy to spot in a release:

- a brand-new scraper package starts its entry with `NEW SCRAPER:` (for
  example `- **NEW SCRAPER: Hotntubes.** ...`);
- a fix or enhancement to an existing scraper package starts its entry with
  `UPDATED SCRAPER:` (for example `- **UPDATED SCRAPER: YouPorn.** ...`);
- shared tooling, installer and release changes that are not tied to one
  package keep their existing descriptive bold lead-in.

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
- `install.sh` — the public installer, kept at the repository root as the
  single entry point for installing scrapers, extractors and dependencies.
- `builder/build_site.sh` — builds the GitHub Pages artifact
  (`_site/main/index.yml` plus zips, and a legacy `_site/index.yml`) through
  `builder/build_release.py --site`.
- `tools/` — installer runtime helpers shared by `install.sh` and the builder
  tools: package selection, `local_env` loading and the standalone yt-dlp
  extractor installer (`tools/install_ytdlp_plugins.py`).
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

### Default trigger words and scraper metadata

Whenever you add a new scraper package or modify an existing one, keep its
manifest metadata current:

- `metadata.trigger_words`: a non-empty list of default filename keywords for
  Scrape Orchestrator's Keyword Triggers. Keep the words specific to the site
  and include joined and spaced forms of multi-word brands. Trigger words live
  only in the manifest; do not add a script `trigger_words()` function or a
  `--trigger-words` CLI flag.
- `metadata.category`: `studio` for a specific studio or brand, `network` for
  a scraper covering more than two studios, `marketplace` for a storefront or
  clip marketplace, or `aggregator` for a multi-studio tube or index. A shared
  runtime, CMS or catalogue family is not a network: KVS is a content management
  system powering many independent sites, and Aylo is a shared catalogue-API
  runtime. Keep such sites as separate packages unless they belong to the same
  named multi-studio network or brand family. Mirrors, domain aliases and
  language variants of one site are not a network: if the base site names are
  the same and only the prefix or suffix differs (for example `.com`/`.net`
  domains or localised hosts), handle them in the same site package rather than
  treating them as separate network brands.
- `metadata.preferred_phase`: the preferred Scrape Orchestrator phase, `2` for
  `studio` and `network` scrapers and `3` for `marketplace` and `aggregator`
  scrapers.

The feature matrix publishes these fields on its searchable page. See
`docs/TRIGGER-WORDS.md` for the full contract and how Orchestrator discovers
the list from installed package manifests.

Package manifests drive builds and installs. Publishing exclusions, family
packages and site-to-family mappings are configured in `builder/packages.toml`.
Do not add release-excluded packages to a release by hand.

A manifest `id` is the lowercase package directory name (`pornhub`, `01tube`,
`roccosiffredifilms`). It must equal the repository directory, which is also
the directory the installer creates under `<scrapers path>/xscrape/`, because
Stash's package manager addresses installed packages by that id. Keep the id
lowercase even when the site brands itself otherwise; new scrapers follow this
convention.

The scraper YAML `name` carries the display name. Use the name as the site
writes it, including its spacing and capitalisation (`Darkness Porn`, `Bang
Bros`, `EPORNER`), rather than the domain string. Every scraper YAML and
manifest `name` is quoted and uses that plain display name, without an `(XS)`
suffix (for example `name: "Darkness Porn"`); Scrape Orchestrator badges
xscrape scrapers itself. Keep the name unchanged between the manifest and
YAML so they sort together in Stash and Orchestrator. The YAML filename stays
lowercase and determines the installed Stash scraper ID. `--scrapers` accepts
either the directory name or the manifest id, case-insensitively.

## Community scraper adoption

This is a standing order: when triage finds an error that comes from a
community scraper, do not patch the community copy. Record the failure in
`docs/BACKLOG.md` and adopt the scraper as an xscrape package.

Every new scraper starts with a community check, not only scrapers found
through triage. Before creating a package, search the installed community
scraper tree and the upstream Stash community collection (when available) for
an existing scraper covering the same site. Match by filename stem,
directory/display name and URL domains or patterns, not just by package name.
If a community scraper exists, treat the package as an adoption below rather
than an independent rewrite: investigate the original first, and disable the
community copy when the xscrape package is deployed.

An adoption is a rewrite into the xscrape fold, not a copy:

- Investigate the original community scraper before rewriting it: read its
  YAML or script plus any overview notes and recent history so its URL shapes,
  metadata mappings, fallbacks and quirks are understood, then carry them over
  or deliberately replace them. Note what the original covered and how the
  rewrite differs in the package README and `CHANGELOG.md`.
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
- Record every replaced community scraper in the package manifest under
  `supersedes.community`:
  ```yaml
  supersedes:
    xscrape:
    - old-package-id
    community:
    - CommunityScraperName
  ```
  The installer reads this list, moves matching installed community packages
  or YAMLs alongside any listed superseded old xscrape packages out of the
  scrapers tree into `<target>/scrapers-disabled/`, and reloads Stash. Use
  `tools/disable_scrapers.py` for the same operation without installing.
  When a standalone package is merged into a network package, list its old id
  under `supersedes.xscrape` on the network package so deployments remove it.
- Disable the community copy as part of deploying the xscrape package on every
  target: move the matching community directory or YAML out of the scrapers
  tree (for example to `.community-backup/` or `scrapers-disabled/`) and reload
  the scraper index, so only one scraper answers for the site.
  `python3 builder/community_check.py --package <id> --disable` performs the
  move safely (use `--dry-run` to preview). Do not leave a covering community
  scraper active after deployment; verify the reload and live-test summary
  report no duplicate community scraper.

For media, add a dedicated yt-dlp plugin when the content is free rather than
paid or behind a paywall, unless a bundled yt-dlp extractor already covers the
site. If a bundled extractor covers it, test it against a real URL first: when
it works, rely on it; when it fails, adopt it too as a local plugin and record
the upstream snapshot in the package README.

Not everything unsupported is backlog work. If a site's media is paid or behind
a membership, or Stash has no action the site can satisfy, record the limitation
in the package manifest description/README (the manifest description feeds the
Notes column in `docs/SCRAPER-FEATURES.md`) and move on. Do not keep a backlog
entry for a permanent limitation such as "no extractor because the video is
paywalled".

## Building a new scraper

When asked to add a scraper or extractor for a site, follow the usual build
process:

1. **Community check first.** Search the installed community scraper tree and
   the upstream Stash community collection for the site's filename stem,
   display name and URL domains or patterns. `builder/community_check.py`
   automates this check and can quarantine a matching community scraper with
   `--disable`. If a community scraper covers the site, treat the work as an
   adoption (see
   [Community scraper adoption](#community-scraper-adoption)) rather than an
   independent rewrite, and disable the community copy when deploying.
2. **Investigate the live site through the proxy.** Fetch representative pages
   for a scene, performer/model, search results and an index or listing page.
   Record the URL shapes, canonicalisation (language prefixes, embeds, query
   noise), metadata sources (JSON-LD, embedded player config, meta tags,
   visible rows), pagination, media renditions, proxy/solver/age/Cloudflare
   behaviour and any fields the site cannot provide. Use the configured proxy
   environment variables; do not hard-code hosts or credentials.
3. **Choose the package shape.** `builder/scaffold_package.py` generates the
   standard manifest metadata (category, preferred phase and trigger words),
   script-only YAML, README and offline tests for a new or adopted site. Prefer
   one network scraper over separate per-site packages: when a site belongs to
   a network that already has a master package, extend that package with the
   brand's URL patterns, host/studio mapping and tests instead of creating a
   new package. When a network has no master package yet, create one package
   covering its brands and set `metadata.category: network`. A shared runtime
   family (`scrapers/_xscrape_kvs`, `scrapers/_xscrape_aylo`, shared network
   runtime) is not a network: KVS is a content management system, not a
   network, and Aylo is a shared catalogue-API runtime, so packages using those
   runtimes stay separate per site or per actual brand family. Use an existing
   family package when the site runs on that shared runtime; otherwise create a
   standalone package under `scrapers/<id>/` only for an independent site or
   brand outside a shared runtime. The package id is the lowercase
   directory/manifest id, the Stash YAML name is the site display name
   without an `(XS)` suffix, the YAML filename is lowercase and the site
   script is `<id>_scraper.py`. Prefer shared helpers (`xscrape_common`) over
   site-specific copies.
4. **Implement the scraper.** Include a standalone CLI and the
   `--stash <camelCaseOperation>` protocol; support every Stash action the
   site can provide (scene by URL/name/fragment/query-fragment, performer by
   URL/name/fragment, studio/tag/group/gallery where exposed). Return `{}` on
   a fragment miss. Honour proxy/solver/impersonation needs, keep the manifest
   trigger words, category and preferred phase current, and support `--index`
   discovery (manifest `metadata.index_url` / `index_urls` or a custom
   provider).
5. **Add the yt-dlp extractor when the content is free.** Check whether a
   bundled yt-dlp extractor covers the site and test it against a real URL
   first. If a bundled extractor works, rely on it; if it fails or none
   exists, add or extend `yt_dlp_plugins/extractor/<site>.py`. Use
   `python3 tools/run_ytdlp.py -F '<url>'` or
   `--simulate --dump-single-json` to exercise the working-tree extractor
   without a stale installed plugin shadowing it. Paid or member-only media is
   a permanent limitation: record it in the manifest notes and README, not as
   an extractor.
6. **Write package files and fixtures.** Include `manifest`, Stash YAML,
   `README.md` (site overview, community-check result, files, actions,
   yt-dlp, proxy, CLI, tests), offline tests and recorded HTML/JSON fixtures
   under `tests/fixtures/`. Tests must not touch the network. Cover URL
   routing, parsers, scene/performer actions, fragment misses, title search
   and extractor format selection.
7. **Wire the package into the collection.** Add `builder/live_targets.toml`
   coverage (scene/performer/search targets, plus `known_issue_*` only for
   permanent site limitations), add any `site_family` mapping in
   `builder/packages.toml`, regenerate the feature matrix with
   `python3 builder/build_feature_matrix.py`, bump manifest
   version/date/content_hash with `python3 builder/bump_manifest_versions.py`,
   and verify with `python3 builder/build_release.py --check`,
   `python3 builder/build_feature_matrix.py --check` and
   `python3 builder/bump_manifest_versions.py --check`. Run
   `python3 builder/check_package.py <id>` to validate the package's manifest
   metadata, script CLI, yt-dlp status, live target and family wiring.
8. **Test the new content only.** Run the new package's tests (plus tests for
   any shared or family code you changed) and the targeted live CLI/extractor
   checks. Do not run the entire suite while building; see
   [Testing and validation](#testing-and-validation).
9. **Document, deploy and commit.** Add a `NEW SCRAPER:` (or `UPDATED
   SCRAPER:`) entry to `CHANGELOG.md`, add the live target, deploy the changed
   package with `./install.sh --stash-container stash` (or the configured
   target), verify the installed copy and reload logs, and commit all code,
   YAML, manifest, test and documentation changes with a descriptive message.
   When adopting a community scraper, disable the community copy and reload so
   only one scraper answers for the site.

## Development environment

- This host is also the Docker host for Stash. The local
  Stash instance **is** the development instance; there is no separate staging
  or dev container.
- Stash runs as the Docker container `stash`
  (`stashapp/stash:latest`) on `10.10.10.6:9999`.
- Stash mounts `/data/stash/config` at `/root/.stash` in the container.
  Scrapers live under `/data/stash/config/scrapers/xscrape/` on the host,
  which is `/root/.stash/scrapers/xscrape/` inside the container.
  The scrapers stay on the mounted config volume and survive container/image
  updates.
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

Before starting an installer, check that no installer is already running in
another session. Concurrent runs can fight over the same target tree; abort
duplicates instead of starting a second one.

```sh
ps -eo pid,ppid,pgid,etime,cmd | grep -E 'install\.sh|install_ytdlp_plugins' | grep -v grep
```

Choose the target explicitly:

```sh
# running Stash container
./install.sh --stash-container stash

# local Stash config directory (contains scrapers/ and plugins/)
./install.sh --stash-local /data/stash/config
```

`install.sh` is the single public installer. A run:

1. Checks the target environment for runtime dependencies (`curl`, `requests`,
   `lxml`, `yaml`, `curl_cffi`). `--install-deps` installs whichever of these
   the container's Python is missing; `--skip-deps` skips the check.
2. Installs scraper packages from `scrapers/` into
   `<target>/scrapers/xscrape/<manifest id>/`, using exactly the files listed
   in each manifest plus `manifest` and `README.md`. `_xscrape_shared` and the
   family package for each selected site are added automatically. Directories
   left by the older lowercase layout are removed as case variants.
3. Merges every package's `yt_dlp_plugins/` into one
   `xscrape/yt_dlp_plugins` extractor package, unless `--no-ytdlp` is given.
   The target defaults to `~/.config/yt-dlp/plugins` or
   `XSCRAPE_YTDLP_PLUGIN_DIR`; `--ytdlp-dir` overrides it.
4. Reloads the scraper index unless `--no-reload` is given.

Selection and options:

| Option | Effect |
| --- | --- |
| `--scrapers LIST` | comma-separated package names or manifest ids; default `all`; `none` skips scrapers |
| `--scrapers-path PATH` | install directory override |
| `--ytdlp` / `--no-ytdlp` | install or skip yt-dlp extractors (default: install) |
| `--ytdlp-dir PATH` | extractor install directory (repeatable) |
| `--no-stash` | install only yt-dlp extractors (default when no target is given) |
| `--list` | list packages and whether each ships extractors |
| `--install-deps` | install missing container runtime dependencies |
| `--skip-deps` | skip the dependency check |
| `--graphql-url URL` | Stash GraphQL endpoint |
| `--no-reload` | do not reload Stash |
| `--dry-run` | print the plan only |

Running `./install.sh` with no options prints usage; passing any other option
without a target installs extractors only.

The installer skips `.*`, `__pycache__` and `*-legacy`. For each
package it keeps only the YAML files the manifest lists, so Stash does not load
two scrapers for the same URLs, and removes case-variant directories left by
older installs.

The script-based scrapers inherit Stash's proxy environment. Do not launch them
through `/usr/bin/env -u HTTPS_PROXY...`; they honour
`HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` (and lowercase forms) and use `curl` or
`urllib` for proxied requests.

Overridable variables:

| Variable | Default |
| --- | --- |
| `XSCRAPE_YTDLP_PLUGIN_DIR` | `~/.config/yt-dlp/plugins` |
| `STASH_GRAPHQL_URL` | `http://127.0.0.1:9999/graphql` |

### Verifying a deployment

```sh
# Files should match the working tree (directory names are lowercase)
cmp scrapers/pornhub/pornhub_scraper.py \
  /data/stash/config/scrapers/xscrape/pornhub/pornhub_scraper.py

# Check for scraper/reload errors after the reload
docker logs --since 10m stash 2>&1 | grep -iE 'scraper|reload|error|panic'
```

### yt-dlp extractors

`install.sh` installs the merged yt-dlp extractors by default; pass
`--no-ytdlp` to skip them. To install them without touching Stash:

```sh
python3 tools/install_ytdlp_plugins.py
```

The default target is one merged package,
`~/.config/yt-dlp/plugins/xscrape/yt_dlp_plugins`, built from every package's
`yt_dlp_plugins/` tree. Pass `--target` to install somewhere else. The
installer also removes the per-site `<package>/yt_dlp_plugins` directories that
earlier versions created. Reloading a long-running daemon is a local-only step,
not part of the public installer.

## Testing and validation

**When building new content, do not run the entire test suite.** Run only the
tests for the content that has just been completed — for example the new
package's tests plus any directly affected shared or family tests — and re-run
only those after follow-up edits. A full-suite run belongs to a dedicated
end-of-task validation pass (or the `full-e2e-test-run` skill), not the build
loop.

Test what you changed while you work. Run the tests for the affected package
(`python -m pytest scrapers/<site>/tests -q`) or a targeted selection rather
than the whole suite after every edit. Re-run only the impacted tests after a
follow-up change.

Run the full test suite from the repository root when a task is complete, or in
a dedicated validation pass:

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
in the package notes and `docs/SCRAPER-FEATURES.md`, not in the backlog.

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
development deployments use `install.sh` as described above.

Local release build output goes to `dist/` (gitignored). `builder/packages.toml`
defines the release repository, branch, tag prefix, exclusions and package
families. Family packages are added as `requires` only when the family
directory exists.

# xscrape

[![Test](https://github.com/xeanalyth/xscrape/actions/workflows/test.yml/badge.svg)](https://github.com/xeanalyth/xscrape/actions/workflows/test.yml)
[![License: AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-blue.svg)](LICENSE)

Over a hundred Stash scrapers and yt-dlp extractors for adult sites, built on a
shared runtime rather than one-off XPath files. Every package is unit tested,
and the whole collection is exercised against the live sites daily, so a site
change gets caught by the test run instead of by you.

## Why xscrape

Most scraper collections are hand-maintained lists of site rules. When a site
changes, something quietly stops working until someone notices. xscrape is
built to keep working:

- **Checked every day.** The whole collection is tested against the real sites
  daily, so breakage is usually found before you run into it.
- **Complete metadata.** Performers, dates, tags and artwork come from wherever
  the site keeps them, not just the title on the page.
- **Clean, consistent tags.** Formatting noise is normalised, duplicates and
  variants are merged, and generic, oversized or unreadable tags are dropped so
  your library stays searchable.
- **Tidy performer names.** Separators and run-together names are fixed, names
  are de-duplicated, and stray fragments of a full name are removed.
- **Works from regions the sites dislike.** Proxies and site challenges are
  handled, so geo-blocked and age-gated sites still return their metadata.
- **Maintained, not abandoned.** When a community scraper breaks, the site is
  brought into xscrape and looked after here.

## Quick start

### Stash scrapers (recommended: Stash's package UI)

The recommended way to install and update the Stash scrapers is through Stash
itself. Add xscrape as a package source in **Settings → Metadata Providers →
Scrapers**:

```text
https://xeanalyth.github.io/xscrape/main/index.yml
```

Set the source's **local path** to `xscrape`, so packages install under
`<scrapers path>/xscrape/`, then install all packages or just the sites you
use. Shared and family packages are pulled in as dependencies automatically.
Remove or disable older xscrape or community scraper directories first, so
Stash does not load two scrapers for the same site.

The previous index URL also keeps working:

```text
https://xeanalyth.github.io/xscrape/index.yml
```

### yt-dlp extractors

yt-dlp extractors are not Stash packages and are installed with the
repository installer. With no Stash target it installs extractors only:

```bash
./install.sh                 # extractors only (default)
./install.sh --list          # show every package and its extractor coverage
```

The installer merges every package's extractors into one package,
`~/.config/yt-dlp/plugins/xscrape/yt_dlp_plugins`; pass `--ytdlp-dir PATH` to
install somewhere else. Re-running also removes the per-site plugin directories
left by older installs. Every extractor is optional: yt-dlp falls back to its
bundled extractors when a local one is absent.

### Installing scrapers with the script

The script installer is for development and for hosts that manage the scraper
directory directly. Give it a Stash target:

```bash
./install.sh --stash-local /data/stash/config
./install.sh --stash-container stash
```

It installs all scrapers by default (or `--scrapers pornhub,kvs`), adds the
shared and family packages they need, checks runtime dependencies, installs
the extractors, and reloads Stash. Run `./install.sh --help` for every option;
`--no-stash` is implied when no target is given. See
[Deploying a development build](#deploying-a-development-build) for details.

### What is supported where

`docs/SCRAPER-FEATURES.md` is generated from the package manifests and lists,
per site, which Stash scene and performer actions and which yt-dlp extractor
are available. The same data is published as a searchable page, in the style
of the community scraper list, at <https://xeanalyth.github.io/xscrape/>;
that page also shows gallery, image and group coverage and the scraped sites.
Check there before reporting a missing action — if a site does not expose the
data, it is recorded as a limitation rather than a bug.

## What is in the tree

```text
scrapers/_xscrape_shared/  shared runtime, cookie store, parsing and Stash protocol helpers
scrapers/_xscrape_*        family packages shared by groups of sites (Aylo catalogue, and the shared runtime)
scrapers/<site>/           one package per site: manifest, YAML, scraper, README, tests
tools/                     installer helpers: package selection and local env
builder/                   build, release, test and live-test tooling (developer-only)
docs/                      feature matrix, scraper classes, tagging and live-test docs
builder/build_site.sh      build the GitHub Pages package index and feature page
install.sh                 deploy scrapers and yt-dlp extractors
```

Each site package follows the community `scrapers-repo-template` layout, so
individual packages can be read, copied or installed on their own. Around 78 of
the site packages also ship a `yt_dlp_plugins/` extractor.

## Development

### Running the test suite

```bash
./builder/test.sh            # picks a Python that has the test dependencies
python -m pytest -q        # or run pytest directly
```

CI runs on Python 3.13, while the shared runtime declares Python >= 3.9; keep
shipped code compatible with 3.9 unless the minimum is raised. Test
dependencies are `pytest`, `PyYAML`, `requests`, `lxml`, `curl_cffi`,
`fastbencode` and `yt-dlp`.

### Discovering fresh live targets

Every package has an `--index` option that returns the content links and titles
found on an index or listing page. It is useful when a live-test target has
gone stale: run it against the site's home page (or any listing page) and pick a
current URL from the JSON result. Every package exposes it from its own site
script.

```bash
# Infer the page from metadata.index_url, the script BASE or URL patterns
python3 scrapers/<site>/<site>_scraper.py --index

# Multi-brand network packages can select a brand for index discovery
python3 scrapers/blurredmedia/blurredmedia_scraper.py --site <site-key> --index

# Use a specific index page and limit the result
python3 scrapers/<site>/<site>_scraper.py \
  --index 'https://<site>/<listing-path>' --index-limit 10

# KVS site packages default to their own site
python3 scrapers/porntrex/porntrex_scraper.py --index

# One JSON object per line, or another URL kind
python3 scrapers/<site>/<site>_scraper.py --index --index-jsonl \
  --index-kind performer
```

The result is a JSON array of `{"url": ..., "title": ...}` entries. Patterns
come from the package's Stash YAML URL lists, with the manifest `metadata`
values as a fallback. A manifest can set `metadata.index_url` for a listing page
that works better than the home page, and `metadata.index_urls` when the index
needs narrower patterns than Stash URL routing. JavaScript-only sites such as
01tube supply their own index provider. The option honours the standard proxy
environment variables and never reads Stash stdin.

A package manifest can also declare scrapers it replaces so deployments do not
leave duplicate entries behind:

```yaml
supersedes:
  xscrape:
  - old-package-id
  community:
  - CommunityScraperName
```

`install.sh` reads these lists from the selected manifests and moves matching
installed community packages/YAMLs and older xscrape package directories out of
the scrapers tree into `<target>/scrapers-disabled/` before reloading Stash.

### Default trigger words and manifest metadata

Packages advertise their default filename keywords in the manifest
`metadata.trigger_words` list for Scrape Orchestrator's Keyword Triggers. The
same metadata records `metadata.category` (`studio`, `network`, `marketplace`
or `aggregator`) and `metadata.preferred_phase` (`2` for studio and network
scrapers, `3` for marketplaces and aggregators); both are shown on the
generated feature matrix.
See [`docs/TRIGGER-WORDS.md`](docs/TRIGGER-WORDS.md) for the contract and how
Orchestrator can discover the list from installed package manifests.

### Package and documentation checks

These run in CI and fail on drift:

```bash
python builder/build_release.py --check              # versions, dates and content hashes match
python builder/build_feature_matrix.py --check       # feature matrix and page are current
python builder/build_release.py --all --dry-run \
  --output /tmp/xscrape-dist                        # every package zip builds
```

After changing a packaged file, refresh manifest versions with
`python3 builder/bump_manifest_versions.py`. Publishing is manual: run the
**Release scrapers index** workflow when a release is intended.

### Proxy configuration

Scrapers honour the standard proxy environment variables, in both upper and
lower case: `HTTP_PROXY`, `HTTPS_PROXY` and `ALL_PROXY`. Every external request
should go through the configured proxy by default.

A site-specific override can be set with `<SITE>_PROXY` (for example
`PORNHUB_PROXY`), which takes precedence over the generic variables for that
site. Proxy credentials and addresses must not be hard-coded in source files;
supply them through the environment instead.

Cloudflare-gated packages can retry through FlareSolverr. See
[`docs/SOLVERS.md`](docs/SOLVERS.md) for a Stash + FlareSolverr Docker
Compose example, environment variables, proxy forwarding, clearance replay and
troubleshooting.

### Deploying a development build

Development builds go straight from the working tree to the local Stash
instance — nothing is built or versioned first. Choose the target explicitly:

```bash
# running Stash container
./install.sh --stash-container stash

# local Stash config directory (contains scrapers/ and plugins/)
./install.sh --stash-local /data/stash/config
```

The installer checks runtime dependencies, installs the selected scrapers (all
by default) with the shared and family packages they need, moves superseded
community scraper packages/YAMLs and older xscrape packages listed in the
manifests to `<target>/scrapers-disabled/`, installs the merged yt-dlp
extractors, then reloads the scraper index. Useful options:

- `--scrapers pornhub,kvs` (or `none`) instead of the whole collection
- `--no-ytdlp` to skip extractors; `--ytdlp-dir PATH` to choose their target
- `--no-stash` to install only extractors, without a Stash target
- `--list` to see every package and whether it ships extractors
- `--install-deps` to install missing runtime dependencies in a container
- `--dry-run`, `--no-reload` and `--help`

Run `./install.sh` with no options for the full option list.

Host-specific paths and any local daemon integration are documented in
`docs/LOCAL-ENVIRONMENT.md`, which is gitignored.

### Adding or adopting a site

- **New package:** copy the shape of an existing `scrapers/<site>/` package —
  manifest, Stash YAML, `*-_scraper.py`, `README.md`, `tests/` — and add a live
  test target in `builder/live_targets.toml`.
- **Adopting a community scraper:** rewrite it as a script scraper (YAML/XPath
  scrapers are not carried over as-is), support every Stash action the site can
  actually provide, return `{}` on a fragment miss rather than `null`, and move
  the community copy out of the scrapers tree.
- Register any release exclusions or family mapping in `builder/packages.toml`
  and regenerate the feature matrix afterwards.

`AGENTS.md` has the full conventions for scraper code, proxy handling,
documentation hygiene and commit expectations.

## Documentation

| Document | Contents |
| --- | --- |
| `docs/SCRAPER-FEATURES.md` | Per-site Stash actions and yt-dlp coverage (generated) |
| `docs/LIVE-TEST-PLAN.md` | Daily live-test target selection, triage and maintenance |
| `docs/KNOWN-ISSUES.md` | Published site, egress and upstream failures; retest guidance |
| `docs/TAGS.md` | Tag normalisation and mapping |
| `builder/README.md` | Build, release, test and benchmark tooling |

## Dependencies

Stash script dependencies use the installed PythonToolsInstaller venv where
available. If it is missing or lacks a package, xscrape falls back to its own
virtualenv under the shared package. No dependencies are installed into system
site-packages.

## Contributing

Commits that add a package or fix a site should include tests, a manifest that
passes `build_release.py --check`, and a regenerated feature matrix. Keep
committed documentation free of host-specific paths and real adult-site page
URLs — use the site's URL shape with placeholders instead. Open an issue if a
live test is failing; the daily run's `results.jsonl` and `summary.md` make the
failure reproducible.

## Licence

xscrape is licensed under the **GNU Affero General Public License v3.0 or
later**. See `LICENSE`.

Some packages are derived from or based on CommunityScrapers code. Their
original notices and attribution are retained in the relevant package files.

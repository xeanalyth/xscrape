# Builder tools

Build, release, test and benchmark tooling for the xscrape collection. The
public installer (`install.sh`) lives at the repository root, installer helpers
live in `tools/`, and everything that only developers run lives here. Log
collection utilities are local-only and live in `.local/`.

## Package and documentation checks

Both checks run in the Test workflow and fail on drift:

```sh
# Version, date and content_hash must match the listed files
python3 builder/build_release.py --check

# docs/SCRAPER-FEATURES.md and builder/scrapers.json must match the tree
python3 builder/build_feature_matrix.py --check
```

Regenerate the matrix and feature data after adding a package, a new Stash
action or a yt-dlp extractor:

```sh
python3 builder/build_feature_matrix.py
```

`builder/matrix.html` is a static page that loads the generated
`builder/scrapers.json`; the page only changes when the page itself changes,
while a release regenerates the data file.

Build the Pages artifact locally:

```sh
./builder/build_site.sh _site
```

This writes `_site/main/index.yml` with relative package paths and zips, a
legacy `_site/index.yml` with absolute paths for the previous source URL, and
the searchable feature page at `_site/index.html` with its data in
`_site/scrapers.json`. The page is copied unchanged from `builder/matrix.html`;
only the data file is regenerated. It follows
the community scraper list layout: one row per package with sites,
scene/gallery/image/group/performer capabilities, yt-dlp and Python
requirements, and last update.

After changing a packaged file, update manifest versions and hashes with
`builder/bump_manifest_versions.py` (or `--check` to verify without writing).

## New and adopted scraper workflow

Three scripts cover the repetitive parts of building or adopting a package:

```sh
# 1. Community check: search active community trees and .community-backup
python3 builder/community_check.py --package <id>
python3 builder/community_check.py --name "Site Name" --host site.com --root /path/to/community
# Move a matching community scraper out of the scrapers tree
python3 builder/community_check.py --package <id> --disable

# 2. Scaffold a new/adopted package (manifest, YAML, script, README, tests,
#    live target and optional family mapping; it does not copy community code)
python3 builder/scaffold_package.py --id <id> --name "Site Name" --host site.com \
  [--adopt-from /path/to/community/scraper] [--family kvs] [--metadata-only] \
  [--live-scene-url https://site.com/scene/1/slug] [--live-search-query "Title"]

# 3. Validate the completed package before deployment
python3 builder/check_package.py <id>
```

`community_check.py` matches by filename stem, directory/display name and URL
domains, according to the ecosystem rules. It scans the roots in
`XSCRAPE_COMMUNITY_SCRAPERS` (loaded from `.env.dev` too) plus
`.community-backup` by default. `--disable` moves a single-YAML package
directory, or only the matched YAML files in a multi-YAML package, into
`.community-backup`; `--dry-run` previews the moves and `--fail-on-match`
turns a match into a non-zero exit for scripted preflight checks.

`scaffold_package.py` generates the script-only YAML, the `--stash` CLI with
`--index`, a manifest with category, preferred phase, trigger words and a
valid content hash, README and offline tests. Parser functions are left as
clearly marked TODO stubs. With `--adopt-from` the README records the inspected
community source and the required quarantine step. It can append or replace a
`builder/live_targets.toml` section and add the package to the
`[site_family]` table.

`check_package.py` is the pre-deployment gate for one or more packages. It
checks the manifest id/name/files/hash/version, manifest metadata (`category`,
`preferred_phase` and `trigger_words`), optional `supersedes.xscrape` /
`supersedes.community` lists, script-only YAML actions and `--stash`
operation names, README, tests, `--index` wiring, absence of community module
imports, yt-dlp coverage (including family-provided extractors), `skip_ytdlp`
for metadata-only packages, live target coverage, family mapping and
CHANGELOG/feature-matrix reminders. It
exits non-zero on errors and does not touch the network.

## Tests

`builder/test.sh` runs the offline suite with whichever Python has the test
dependencies; it reads `XSCRAPE_TEST_PYTHON` from the environment or the
gitignored `.env.dev`:

```sh
./builder/test.sh          # forward extra args to pytest
```

## Testing repository yt-dlp extractors

`tools/run_ytdlp.py` runs yt-dlp with an empty temporary `XDG_CONFIG_HOME` and
the working-tree `scrapers/` directory as the only plugin directory, so a stale
installed plugin cannot shadow the extractor under test:

```sh
python3 tools/run_ytdlp.py -F '<url>'
python3 tools/run_ytdlp.py --ytdlp ~/path/to/yt-dlp --simulate --dump-single-json '<url>'
python3 tools/run_ytdlp.py --no-plugins -F '<url>'   # bundled extractors only
```

`--no-plugins` sets `YTDLP_NO_PLUGINS=1`; both modes use `--ignore-config`.
The default binary is `XSCRAPE_YTDLP_BIN` or `yt-dlp` on `PATH`.

## Daily live plugin tests

`live_plugin_tests.py` exercises every package against real sites: the
installed Stash scraper via GraphQL and the local yt-dlp extractor via
`--simulate`. Targets come from the Stash library first, then from
`builder/live_targets.toml` fallbacks.

```sh
# Full daily run (also used by cron)
builder/daily_plugin_tests.sh

# Manual subset, with target resolution but no live calls
python3 builder/live_plugin_tests.py --dry-run --package pornhub
python3 builder/live_plugin_tests.py --package bdsmx --package xnxx

# Only one half of the matrix
python3 builder/live_plugin_tests.py --kind stash
python3 builder/live_plugin_tests.py --kind ytdlp
```

Results are written under `logs/live-tests/<timestamp>/` with
`results.jsonl`, `summary.md` and `status.json`. `logs/live-tests/latest`
points at the newest run. Persistent site limitations can be tagged with
`known_issue_stash` / `known_issue_ytdlp` in `builder/live_targets.toml`; they
remain visible in the summary but do not fail the daily job.

The cron entry runs `builder/daily_plugin_tests.sh` from the repository root.

See `docs/LIVE-TEST-PLAN.md` for target discovery, triage and maintenance.

## Timeouts

Use the benchmark tool to check a queue timeout/concurrency setting:

```sh
python3 builder/scraper_benchmark.py --collection \
  --query "some scene title" --concurrency 6 --timeout 90
```

Results from the collection after stripping search-result images:

```text
37 scrapers, concurrency 6, wall 31.3s
slowest: porn300 22.3s, vip4k 13.9s, pornmegaload 7.2s
most: 1-5s
```

Stash itself has a 60-second scraper HTTP timeout. Raising the queue deadline
does not help a scraper that cannot finish inside 60 seconds; those scrapers
need to be fixed or removed.

## Cookies

The shared cookie store can be inspected and seeded with
`builder/cookies.py`:

```sh
python3 builder/cookies.py list
python3 builder/cookies.py seed --url <site-url> --cookie 'session=value'
python3 builder/cookies.py export --output /tmp/cookies.txt
python3 builder/cookies.py clear
```

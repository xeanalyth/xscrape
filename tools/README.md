# Scraper log collector

Stash already writes all scraper activity to its container log: `loadURL`
lines, script stderr/tracebacks, parse warnings, HTTP errors and
`scrapeSingleScene` failures. A local downloader writes its own
Stash/finalizer activity to a separate log file; the path is documented in the
local-only environment notes.

`scraper_logs.py` follows both and keeps a structured, greppable record for
every scraper, not just the ones in this collection.

## Files

| Path | Contents |
| --- | --- |
| `logs/events-YYYY-MM-DD.jsonl` | Every relevant event as JSON |
| `logs/errors-YYYY-MM-DD.log` | Warnings/errors in plain text |
| `logs/latest.jsonl` | Symlink to the current event file |
| `logs/errors.log` | Symlink to the current error file |
| `logs/scraper-status.json` | Per-scraper counters and last error (mirrored on each save) |
| `logs/collector-state.json` | Collector internals (follow offsets, `status` map) |
| `logs/collector.log` | Collector start-up/runtime errors |

Each JSON event looks like:

```json
{
  "source": "stash",
  "level": "error",
  "kind": "scraper_error",
  "ts": "2026-12-05 10:18:39",
  "scraper": "Dogfart Network",
  "message": "Unable to get Algolia authentication for 'interracialpickups'",
  "urls": ["https://www.interracialpickups.com"],
  "raw": "..."
}
```

## Usage

```sh
# Background collector
python3 tools/scraper_logs.py start
python3 tools/scraper_logs.py status
python3 tools/scraper_logs.py stop

# Recent problems, grouped by repeated signature
python3 tools/scraper_logs.py report --hours 6 --errors

# One scraper
python3 tools/scraper_logs.py report --hours 24 --scraper Kink --errors

# Raw events for scripts / jq
python3 tools/scraper_logs.py report --hours 6 --errors --json

# Include high-volume noise (see Notes)
python3 tools/scraper_logs.py report --hours 6 --errors --include-noise
```

`start` is idempotent. A cron entry checks every two minutes and restarts the
collector if it is not running; another starts it at boot. Logs older than
21 days are removed automatically.

## Package and documentation checks

Both checks run in the Test workflow and fail on drift:

```sh
# Every manifest version must match the hash of its listed files
python3 tools/build_release.py --check

# docs/SUPPORTED-FEATURES.md must match the packages in the tree
python3 tools/build_feature_matrix.py --check
```

Regenerate the matrix after adding a package or a new Stash action or yt-dlp
extractor:

```sh
python3 tools/build_feature_matrix.py
```

Build the Pages source-index artifact locally:

```sh
./build_site.sh _site
```

This writes `_site/main/index.yml` with relative package paths and zips, plus a
legacy `_site/index.yml` with absolute paths for the previous source URL.

## Daily live plugin tests

`live_plugin_tests.py` exercises every package against real sites: the
installed Stash scraper via GraphQL and the local yt-dlp extractor via
`--simulate`. Targets come from the Stash library first, then from
`tools/live_targets.toml` fallbacks.

```sh
# Full daily run (also used by cron)
tools/daily_plugin_tests.sh

# Manual subset, with target resolution but no live calls
python3 tools/live_plugin_tests.py --dry-run --package pornhub
python3 tools/live_plugin_tests.py --package bdsmx --package xnxx

# Only one half of the matrix
python3 tools/live_plugin_tests.py --kind stash
python3 tools/live_plugin_tests.py --kind ytdlp
```

Results are written under `logs/live-tests/<timestamp>/` with
`results.jsonl`, `summary.md` and `status.json`. `logs/live-tests/latest`
points at the newest run. Persistent site limitations can be tagged with
`known_issue_stash` / `known_issue_ytdlp` in `tools/live_targets.toml`; they
remain visible in the summary but do not fail the daily job.

The cron entry is installed as:

```cron
17 4 * * * /home/jared/xscrape/tools/daily_plugin_tests.sh
```

See `docs/LIVE-TEST-PLAN.md` for target discovery, triage and maintenance.

## Timeouts

Use the benchmark tool to check a queue timeout/concurrency setting:

```sh
python3 tools/scraper_benchmark.py --collection \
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

## Notes

- Known-harmless warnings are still written to the JSONL event stream (marked
  `"noise": true`) but are left out of `errors.log` and `report` by default.
  The current patterns are Stash's `Error parsing date string ...` and
  `Could not set image ... context canceled`. Use `--include-noise` to see
  them; inspect `latest.jsonl` or the raw log if you need every line.
- Stash writes logrus output to stderr, so the collector merges the Docker
  log's stderr into stdout before parsing.
- The collector starts the local downloader log at the end of the file on first
  run to avoid replaying the whole historical file. Stash is backfilled from the
  last saved timestamp (six hours on a fresh start).
- No proxy or credentials are needed: the collector only reads local Docker
  logs and the local downloader log file.

---
name: Stash Scraper Log Triage
description: Scan xscrape's flock-guarded cron output and Stash/local downloader scraper logs, triage failures, and update docs/BACKLOG.md.
---

# Stash scraper log triage

Use this skill when asked to review recent scraper output, triage daily live
tests or Stash/local downloader logs, or refresh `docs/BACKLOG.md`.

The job is **read-only analysis first**. Do not change scraper code, targets or
Stash data unless the user separately asks for fixes. The deliverable is an
evidence-based update to `docs/BACKLOG.md`.

## Ground rules

- Run everything from the repository root. Set the local no-proxy list for any
  command that talks to Stash or the local downloader daemon:

  ```sh
  export NO_PROXY="localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin"
  export no_proxy="$NO_PROXY"
  ```

- The local downloader and reference trees are read-only. Never edit, move or
  delete files there. Host-specific paths are in `docs/LOCAL-ENVIRONMENT.md`.
- `logs/` is gitignored. Read it freely, but never add it to git. Only
  `docs/BACKLOG.md` should be modified by this skill.
- Deploy first, then triage. The daily harness drives the scrapers installed in
  `/data/stash/config/scrapers/xscrape/`, not the working tree. If the working
  tree differs from the installed copy, a failure may already be fixed on disk.
  Check with `cmp`/`diff` before calling it a regression; see "Deploy check".
- Never treat a single failure as a site change. Look for recurrence across
  runs and for the same package in Stash and yt-dlp results.
- Preserve existing backlog entries. Mark resolved items with
  `~~strikethrough~~` and a short reason; do not silently delete history.

## Step 1 — Take a snapshot

Start with the helper, which summarises cron/flock state, collector health,
recent live runs and recurring failures:

```sh
python3 .opencode/skills/stash-scraper-triage/scripts/snapshot.py
```

Useful options:

```sh
python3 .opencode/skills/stash-scraper-triage/scripts/snapshot.py --runs 30 --days 7
python3 .opencode/skills/stash-scraper-triage/scripts/snapshot.py --json
```

The snapshot is a starting point, not the final analysis. Follow up on every
failure and warning group it reports.

## Step 2 — Check the cron/flock plumbing

The scheduled output is only trustworthy if the jobs actually ran and did not
overlap.

Expected `crontab -l` entries in this repo:

```cron
*/2 * * * * /usr/bin/flock -n /tmp/scraper-log-collector-cron.lock \
  /usr/bin/python3 /home/jared/xscrape/tools/scraper_logs.py start --backfill-hours 6
@reboot /usr/bin/flock -n /tmp/scraper-log-collector-boot.lock \
  /usr/bin/python3 /home/jared/xscrape/tools/scraper_logs.py start --backfill-hours 6
17 4 * * * /home/jared/xscrape/tools/daily_plugin_tests.sh
```

Checks:

- **Lock actually held?** The lock file existing proves nothing; the lock may be
  free. Test it (exit code 1 means held):

  ```sh
  flock -n /tmp/scraper-log-collector-cron.lock true; echo "collector cron lock: $?"
  flock -n /tmp/scraper-log-collector-boot.lock true; echo "collector boot lock: $?"
  flock -n logs/live-tests/.run.lock true; echo "live-test lock: $?"
  ```

  `daily_plugin_tests.sh` takes its own `flock` on
  `logs/live-tests/.run.lock`. If that is held, a live run is in progress:
  triage the newest **complete** run and note the active run, do not read a
  half-written `latest`.

- **Collector alive?**

  ```sh
  python3 tools/scraper_logs.py status
  test -r logs/collector.pid && ps -o pid,etime,cmd -p "$(cat logs/collector.pid)"
  ```

  Look for a stale PID, `running: no`, or a last event older than a few
  minutes during normal library activity. Report collector downtime as a
  tooling finding, not a scraper failure.

- **Cron ran?**

  ```sh
  tail -50 logs/live-tests/cron.log
  ```

  A daily run should appear around 04:17. Check its exit status and whether the
  wrapper logged `another live test run is active; skipping`.

- **Stale locks or overlaps.** A leftover lock file is harmless if the flock
  test above says it is free. A real overlap is a finding: record the run IDs
  and the reason (manual run during cron, collector restart loop, etc.).

## Step 3 — Scan the outputs

Read the newest complete run first:

```sh
ls -lt logs/live-tests | head
readlink -f logs/live-tests/latest
sed -n '1,120p' logs/live-tests/latest/summary.md
cat logs/live-tests/latest/status.json
```

`results.jsonl` is one JSON object per line, so do **not** run `json.tool` on
the whole file. Extract failures with:

```sh
python3 - <<'PY'
import json, pathlib
p = pathlib.Path("logs/live-tests/latest/results.jsonl")
for line in p.read_text().splitlines():
    r = json.loads(line)
    if r.get("status") not in ("pass", "skip"):
        print(r["package"], r["type"], r["status"], r["seconds"], r["target"])
        print("   ", (r.get("error") or "").splitlines()[0][:300])
PY
```

Then look for recurrence across older runs (the snapshot already does this,
but verify the runs):

```sh
ls -1dt logs/live-tests/20* | head -20
```

Scan the collector output for failures the live tests do not cover:

```sh
python3 tools/scraper_logs.py report --hours 24 --errors --limit 300
python3 tools/scraper_logs.py report --hours 24 --limit 300          # warnings too
python3 tools/scraper_logs.py report --hours 24 --json > /tmp/report.json
grep -iE 'error|warn|traceback|timeout|403|429|503|EOF' logs/errors.log | tail -100
tail -100 logs/live-tests/cron.log
```

Useful extra sources:

- `logs/events-YYYY-MM-DD.jsonl` — structured Stash/local-downloader events;
  filter by scraper name, URL, or level when `report` is too coarse.
- `logs/scraper-status.json` — per-scraper counters and last error.
- The local downloader log — rollback/finaliser failures (read-only; path in
  `docs/LOCAL-ENVIRONMENT.md`). Ignore routine queue backoff noise unless it
  persists.
- Installed scraper tree `/data/stash/config/scrapers/xscrape/` and the
  installed yt-dlp plugin root documented in `docs/LOCAL-ENVIRONMENT.md`.

Filter out known noise before analysing: year-less date parsing warnings,
cancelled image downloads, `context canceled`, routine `Stash busy ... backing
off`, and deferred plugin reloads during active downloads. Use
`--include-noise` only when checking whether noise has changed.

## Step 4 — Classify each finding

Follow the triage table in `docs/LIVE-TEST-PLAN.md` ("Triage rules"). Put every
finding in exactly one bucket:

1. **Installed/working-tree drift** — the fix is on disk but not deployed.
   Verify with:

   ```sh
   diff -u /data/stash/config/scrapers/xscrape/<Package>/<file> \
           <package>/<file>
   ```

   Do not log as a new regression; log as a deploy/verification item if it
   affects triage.

2. **Stale or bad test target** — one URL fails, another passes; a library
   record is fabricated/deleted; a curated fallback 404s. Check
   `tools/live_targets.toml` and whether the target came from the library.

3. **Transient / egress** — proxy 503, one-off timeout, rate limit (429),
   Cloudflare/age gate, per-video CDN failure. Require evidence such as a
   retry passing or a matching log line.

4. **Real scraper regression** — the same package/action fails repeatedly
   across runs or both Stash and yt-dlp break after a site change. Include the
   failing URL, error text, and whether it is isolated or package-wide.

5. **Known issue** — already tracked as `known_issue_stash` /
   `known_issue_ytdlp` in `tools/live_targets.toml`. If it now passes, say so
   and update or remove the known-issue entry only if asked.

6. **Non-scraper finding** — Stash/local downloader/plugin/tooling problem
   (transcode, auth, queue, manifest drift, noisy plugin). Goes in the
   non-scraper or repository/tooling section, not "Live failures to fix".

7. **Noise / already covered** — do not add a new entry. Reuse the existing
   one if the evidence strengthens it.

For each real finding capture: package, type (Stash/yt-dlp), action if known,
date/time and run ID, target URL, the shortest decisive error line, how many
runs it recurred in, and whether the installed copy matches the tree.

## Step 5 — Update `docs/BACKLOG.md`

Make a focused edit, not a rewrite. The backlog keeps only open items; resolved
entries move to `docs/BACKLOG-ARCHIVE.md` (see step 3). Both files are
local-only and gitignored.

1. **Refresh the header status paragraph.** It starts with
   "Latest full run (...)". Update the timestamp, counters and package count
   from the chosen complete run, plus a one-line summary of what changed. Keep
   the prior baseline sentence when still relevant.

2. **Put new items under the right heading:**

   | Finding | Section |
   | --- | --- |
   | Repeated unexpected package failure | `## Live failures to fix` |
   | New package/action/extractor support | `## Added capabilities` |
   | Wrong field types, bad parsing, bad output | `## Data-quality fixes` |
   | Missing performer/search/extractor/test coverage | `## Capability gaps` |
   | Transcode, auth, plugin, CDN, queue issues | `## Non-scraper log findings (DATE scan)` |
   | Stale targets, known-issue changes, deploy notes | `## Test-data maintenance` |
   | Manifest/tooling/CI problems | `## Repository and tooling findings (DATE)` |

   Add a dated subsection (`### <package> — <symptom> (YYYY-MM-DD)`) for
   substantial findings. Use the document's existing voice: bold lead-in,
   evidence, root cause, then action/pending work.

3. **Deduplicate.** Search first:

   ```sh
   grep -niE 'package|url|error fragment' docs/BACKLOG.md
   ```

   If an entry exists, extend it with the new evidence instead of adding a
   second bullet. If it is fixed, move the entry to
   `docs/BACKLOG-ARCHIVE.md` under a dated heading (or strike it
   through and add a short `(resolved YYYY-MM-DD)` note when the user asked to
   keep it inline); update or remove the corresponding known-issue entry only
   when the user asked for fixes.

4. **Keep pending actions explicit.** A failure entry should say what to do
   next: refresh target, deploy, add fixture, extend impersonation, clean
   library URL, etc. Update `## Suggested order of work` when priorities
   change.

5. **Do not invent fixes or claim verification you did not perform.** If you
   only analysed logs, write "pending" or "not yet retested". If a targeted
   retest was run, include the command and the result.

## Step 6 — Verify the update

```sh
git diff --stat
git diff -- docs/BACKLOG.md
```

Confirm:

- only `docs/BACKLOG.md` changed (plus skill files if that was the
  task);
- counters and timestamps match `logs/live-tests/<run>/status.json`;
- every new failure has a target and a decisive error line;
- no duplicate entry was created;
- no `logs/` content is staged;
- resolved items are struck through, not deleted;
- markdown tables/links still render.

If code, targets or manifests were changed as part of the task, also run:

```sh
python3 -m pytest -q
python3 tools/build_release.py --all --dry-run --output /tmp/xscrape-dist
```

and deploy before re-running the live tests.

## Final report to the user

Summarise briefly:

- which run and log window were analysed;
- cron/flock/collector health;
- counts and names of real regressions vs stale/transient/known findings;
- what was added or updated in `docs/BACKLOG.md`;
- anything still pending that needs a deploy, Stash data cleanup or a target
  refresh.

# Daily live test plan

This plan exercises every xscrape package against real sites every day. It is
deliberately layered: fast offline tests catch parser regressions, while the
live tests catch site changes, proxy/geo problems and integration failures with
the installed Stash and yt-dlp versions.

## What gets tested

Each package is covered in up to two ways:

1. **Stash scraper** — URL tests go through `scrapeSceneURL` /
   `scrapePerformerURL`, which exercises Stash's real `sceneByURL` /
   `performerByURL` router. Title/search tests use `scrapeSingleScene` /
   `scrapeSinglePerformer` for the specific scraper. This distinction matters:
   `scrapeSingleScene` with a URL fragment invokes fragment scraping, not the
   URL action.
2. **yt-dlp extractor** — the local `yt_dlp_plugins/` tree is loaded by
   `yt-dlp --plugin-dirs ~/xscrape --simulate --dump-single-json` and asked to
   resolve a real media page. The subprocess uses an isolated
   `XDG_CONFIG_HOME`, so installed `~/.config/yt-dlp/plugins` copies cannot
   shadow the working-tree extractor under test.

The KVS family ships sixteen site packages; each one is tested as its own
Stash scraper and inherits the family's yt-dlp extractors.
`iporntv` has both a Stash script scraper and a yt-dlp extractor and is
published like every other package. `redtube` is Stash-only in this suite and
uses a local extractor for downloads.

## Target selection

Targets are resolved in this order:

1. An explicit override in `builder/live_targets.toml`.
2. A real URL from the Stash library whose URL matches the package's manifest
   patterns (`scene_urls`, `performer_urls`, `group_urls`). This is preferred
   because it reflects what is actually in the library.
3. A URL mentioned in the package README or tests that matches the package's
   URL patterns.
4. If none of the above exists, the test is reported as `no target` rather than
   silently skipped.

Where several candidates exist, the harness rotates by day of year so the
suite does not hammer the same scene every day. When a package supports both
scene and performer URLs, the primary action also alternates daily. Packages
with `sceneByName` / `performerByName` also rotate search tests into the same
schedule, so those actions are exercised alongside URL scraping.

Some packages cannot be discovered reliably from the library (Cloudflare
sites, redirect wrappers, sites not present in Stash). Those have curated
fallbacks in `builder/live_targets.toml`.

## Cadence and load

- **Daily:** one live Stash test and one live yt-dlp test per package, rotating
  targets.
- **Concurrency:** 4 by default (`--concurrency` to override).
- **Timeouts:** 90 s per Stash scrape, 120 s per yt-dlp run.
- **Proxy:** yt-dlp uses the standard proxy environment variables when set,
  otherwise the proxy in the local yt-dlp config. Stash scrapers inherit Stash's
  own proxy environment. The Stash GraphQL endpoint is always local and bypasses
  the proxy. Packages marked `ytdlp_direct = true` in
  `builder/live_targets.toml` bypass the proxy because the shared egress is
  blocked for that site (currently PornDoe and AlohaTube).
- **Read-only:** the harness never writes to Stash. It only calls the scrape
  queries.

The daily run is started by:

```sh
builder/daily_plugin_tests.sh
```

Cron entry:

```cron
17 4 * * * <repo>/builder/daily_plugin_tests.sh
```

The wrapper takes a `flock` so a manual run and the cron run cannot overlap.
Logs are appended to `logs/live-tests/cron.log`.

## Results

Each run writes:

```text
logs/live-tests/<YYYY-MM-DDTHH-MM-SS>/
  results.jsonl     # one JSON record per test
  summary.md        # human-readable report
  status.json       # pass/fail counters for automation
logs/live-tests/latest -> <latest run>
```

`summary.md` includes:

- pass/fail/known/skip counts,
- every unexpected failure with its target and error,
- known issues that need manual action (cookies, egress, unavailable hosts),
- packages with no live target,
- slowest tests,
- static coverage gaps (missing performer/search actions, missing yt-dlp
  extractor, missing unit tests),
- a per-package Stash/yt-dlp result table.

`builder/live_targets.toml` can mark `known_issue_stash` or
`known_issue_ytdlp` for a package. The test still runs; a failure becomes a
`known` result with the configured reason, so a permanent site limitation does
not keep the daily job red. If a known issue starts passing, it is reported as
a pass. The published list and retest guidance are in
[KNOWN-ISSUES.md](KNOWN-ISSUES.md).

The tool exits non-zero when any **unexpected** test fails, which makes the
cron run usable from monitoring or notification tooling.

## Triage rules

When a daily test fails, classify it before changing code:

| Symptom | Likely cause | Action |
| --- | --- | --- |
| `no scene result` on one URL, another URL passes | stale scene, removed content, transient site issue | update the override or let rotation pick another target |
| all URLs fail for one package | site change, scraper regression, API change | fix the scraper; add a fixture/test |
| yt-dlp `Unsupported URL` after a redirect | extractor delegates to a host with no matching extractor | add delegation/host support |
| `403`, `Just a moment...`, age-verification | Cloudflare/geo/age gate | use impersonation/cookies or document the limitation |
| `503` tunnel failure | proxy egress or host block | retry; consider a direct-site exception only if documented |
| `no target` | manifest URL patterns do not match any library scene and no fallback exists | add a `builder/live_targets.toml` entry |
| `known` | permanent site/egress limitation documented in the override | fix the limitation, or keep it as a known issue and review periodically |
| `scraper not installed` | package manifest id is not an installed scraper id | fix the mapping or install the missing package |
| duplicate community scraper | a community YAML shares the filename/name with the local package and shadows it | move the community copy outside the scrapers tree and reload |

## Maintenance

- Add a `[packages.<id>]` block to `builder/live_targets.toml` when a package has
  no reliable library target.
- When a target dies permanently, replace the override with a fresh real URL.
  Every site script supports `--index [URL]`, which lists the links and titles
  on the home page (or a given listing page) using the package's URL patterns.
  Use it to find a current replacement instead of guessing from stale fixtures.
- When a site changes URL shape, update the manifest patterns and the package
  README/tests first, then the live target.
- Run the offline suite before deploying changes:

  ```sh
  python -m pytest -q
  python builder/build_release.py --all --dry-run --output /tmp/xscrape-dist
  ```

- Refresh the `Partial title` column with
  `python3 builder/partial_title_audit.py`. The read-only audit picks one
  split-friendly scene title per scraper, runs head/middle/tail/short-head
  searches through Stash, writes `logs/partial-titles/<timestamp>/`, and emits
  `matrix.json` for `PARTIAL_TITLE_AUDIT` in
  `builder/build_feature_matrix.py`.
- Review `logs/live-tests/latest/summary.md` weekly and turn repeated failures
  into scraper fixes or explicit limitations.
- **Triage the installed copy.** The harness drives the scrapers installed
  under the Stash scrapers path, not the working tree. Deploy before calling a
  failure a regression; a fix that is only on disk still fails the run.
- **Do not start a run while plugins are mid-write or a yt-dlp upgrade is in
  progress.** A partially saved extractor changes registration for the whole
  collection, and replacing the interpreter mid-run produces `yt-dlp not found`
  and import errors that look like extractor failures. Finish the edit, run the
  offline suite, reload the plugins, then start the run.
- **A deferred plugin reload is expected** while downloads are active. Treat it
  as a retry, not a failed deployment.
- **Retry before changing code.** A single `403`/`503`/timeout, a per-file CDN
  error or a proxy tunnel failure is usually transient; file a scraper change
  only when the failure repeats or the same package fails on both paths.

## Coverage gaps

The daily summary reports these static gaps automatically:

- packages with scene URL support but no performer URL support,
- packages with no `sceneByName` action,
- packages without a yt-dlp extractor,
- packages without unit tests.

Not every gap is a defect: some sites do not expose performer pages, and some
packages are intentionally Stash-only. Gaps should be reviewed against the
site's actual capabilities before being added to the enhancement backlog.

The current triage and prioritised backlog live in
[BACKLOG.md](BACKLOG.md), which is a local-only working document.

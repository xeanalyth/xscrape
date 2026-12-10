# Auto backlog

This is the living output of the daily live test plan. It records failures that
are not just stale test data, plus capability gaps that would make the
collection more useful in normal Stash and yt-dlp use.

Only open items belong here. Resolved incidents, run history, the yt-dlp
extractor audits and the capability changelog live in
[AUTO-BACKLOG-ARCHIVE.md](AUTO-BACKLOG-ARCHIVE.md); move an item
there once it is fixed and verified.

The authoritative run data is the newest **complete full run** under
`logs/live-tests/`. Do not rely on `logs/live-tests/latest` on its own: it
follows the most recent invocation, including single-package retests and runs
still in progress. This document is the human triage layer on top of that full
run.

## Status

Latest complete full run (2026-12-10 16:04:16): **174 passed, 0 failed, 6 known
issues, 1 skipped** across 107 package/site tests. No unexpected package
failure is open. The known issues are BangBros (Aylo catalogue rejects its
release ids), two xRedWap egress failures, two HQPorner Cloudflare failures and
a transient 12milf HTTP 429; the skip is `steproleplay` yt-dlp (HLS CDN 404).

That run predates the 2026-12-11 additions (YouPorn, PornoLab, YouJizz,
Rule34Video, AnalVids, NastyClub, RealityLovers and the Faplane/VidZX performer
work), so treat 107 as a stale coverage count until the next full run. The
interactive-session noise from 2026-12-10/11 is either fixed or tracked below;
the detailed history is in [AUTO-BACKLOG-ARCHIVE.md](AUTO-BACKLOG-ARCHIVE.md).

Triage window 2026-12-11 01:00-02:20 (logs only; no new full run): the log
collector and both flock guards are healthy, and the two manual reruns under
`logs/live-tests/manual-nasty-reality*` passed. Two first-party action bugs were
fixed and verified: SexyHub title-only `sceneByQueryFragment` (commit 421e7f3)
and YouJizz `sceneByName` returning an object instead of a list (the final
package added at 02:10 now returns a list). One new first-party bug remains
open: Rule34Video mistakes a trailing number in a title for a video id. The
same session reproduced the Stash `null`-output panic and the false EOF
attribution; both are extended below.

## Live failures to fix

No live-test package failure is open as of the 2026-12-10 16:04:16 full run.
One first-party action bug is open outside that suite. Add a new repeated
failure here with the package, type, target URL, decisive error line and
whether the installed copy matches the tree; move it to the archive once it is
fixed and verified.

### Rule34Video — title-ending digits treated as a video id (2026-12-11)

`scene_from_fragment` applies the `VIDEO_ID_RE` shortcut to the `title` before
the title search. A title-only `sceneByQueryFragment` whose title ends in a
5-18 digit run (for example `Threeway facefucked sub gags on maledom cock
8382530`) is therefore fetched as `https://rule34video.com/video/8382530/`.
That URL returns HTTP 404 and the script aborts before `scene_for_title` runs,
so a search that could have matched never happens. Observed at 01:57:03 and
01:58:04, and reproduced on 2026-12-11:

```sh
printf '%s' '{"title":"Threeway facefucked sub gags on maledom cock 8382530"}' \
  | python3 rule34video/rule34video_scraper.py --stash sceneByQueryFragment
# Operation sceneByQueryFragment failed: HTTP 404 for https://rule34video.com/video/8382530/
# {}
```

The installed copy matches the working tree. Apply the numeric-id shortcut only
to `code`, `filename` or a real URL, or catch the 404 and fall through to the
title search. Add a regression test for a title that ends in digits.

## Known issues

The items below are tracked as `known_issue_stash` / `known_issue_ytdlp` in
`tools/live_targets.toml`, so the daily job reports them separately from
unexpected regressions. Retest before treating any of them as a new
regression.

### 12milf — HTTP 429 under repeated runs

`12milf` rate-limits repeated live test runs with HTTP 429, affecting both the
Stash and yt-dlp paths. A single daily run usually passes; the 16:04 run hit
the limit on the Stash search test after several back-to-back full runs.
Re-check before treating it as a scraper regression.

Priority: low (site rate limit).

### xRedWap — proxy tunnel / HTTP 503

The configured HTTP proxy returns `CONNECT 503` for `xredwap.com`, and a direct
connection times out from this host. The Stash script can also surface
`curl: (22) The requested URL returned error: 503` when the proxy passes the
error through as an HTTP response; that is the same egress failure, not a
scraper parse bug. The SOCKS5 proxy on the same host also times out. There is
no other egress available here, so this stays a documented environment
limitation until a working route exists.

FlareSolverr fallback was added to the Stash script and yt-dlp plugin for
Cloudflare/403/429/503 responses (and for any failure when
`XREDWAP_FLARESOLVERR_URL`/`FLARESOLVERR_URL` is set explicitly). It does not
fix the current block: the FlareSolverr host also times out reaching
xredwap.com.

Re-checked 2026-12-10: proxy still `Tunnel connection failed: 503 Service
Unavailable`, direct still times out, FlareSolverr still times out.

Priority: medium (environment-dependent).

### HQPorner — Cloudflare challenge returns 403

Both the Stash scraper and the yt-dlp extractor now receive a Cloudflare
`Just a moment...` page with HTTP 403. Browser headers do not help and
`curl_cffi` impersonation still gets the challenge. FlareSolverr support was
added to both paths: they retry the page through `FLARESOLVERR_URL` (default
`http://flaresolverr:8191/v1`) when the direct request is blocked or returns a
challenge page.

Status 2026-12-10: FlareSolverr occasionally solves the challenge and returns
the full page, but subsequent requests time out after 60-120 seconds until the
service is restarted. The Stash path uses a 45-second cap to stay inside
Stash's scraper timeout; the yt-dlp path allows 120 seconds. This remains an
anti-bot/egress block, not a parser change; retest after a FlareSolverr restart
before treating it as a new regression.

Priority: medium (environment-dependent).

### xvideos.red — RED membership required

`xvideos.red` is the premium RED mirror, not a free xvideos.com mirror. Its page
marks sampled videos as `is_premium` / `is_ppv`, and the player endpoint
returns `{"result": false, "code": 403, "message": "You need to be a RED
member to access this feature"}` even though the equivalent xvideos.com URL
exists. A free download cannot be produced without RED membership cookies.

The local yt-dlp extractor now matches `xvideos.red` video URLs and reads the
JSON body of the player's 403 response, raising that server message as an
expected extractor error. Callers therefore see "You need to be a RED member to
access this feature" instead of `Unsupported URL` or "No video formats found".
With a RED member cookie jar (`--cookies`) the same endpoint supplies the media
URLs, so no separate extractor is needed for members.

Re-checked 2026-12-10: the sample returns HTTP 200 with `is_premium` markers on
both the proxy and direct routes, and the local plugin now propagates the 403
membership message. The media itself stays paid.

Priority: low (content is paid).

### StepRoleplay — yt-dlp HLS CDN 404

Scene metadata scraping works, but the JSON-LD `embedUrl`
(`cdn1.steproleplay.com/.../ts.m3u8`) and the ad-SDK player behind it return
HTTP 404 for every sampled scene, so `tools/live_targets.toml` sets
`skip_ytdlp = true`. Re-checked 2026-12-10: the scene page still returns 200 and
the manifest still 404s. The yt-dlp extractor now reports the underlying fetch
error alongside the failing URL, for example:

```text
Media manifest is unavailable: https://cdn1.steproleplay.com/ts/<hash>/ts.m3u8:
Failed to download m3u8 information: HTTP Error 404: Not Found
```

Keep the skip until the CDN works, then remove it and confirm the extractor
resolves formats.

Priority: low (upstream CDN).

### BangBros — Aylo catalogue rejects release ids

The Aylo catalogue accepts the BangBros site token but answers
`{"code": 2115, "message": "Cannot process entity."}` for its release ids, and
the brand is absent from the catalogue list. The other nine Aylo-family
packages pass. Revisit when Aylo restores the BangBros catalogue, or add an
HTML fallback.

Priority: medium (upstream).

## Capability gaps

### getdown reload endpoint leaves stale status listeners

`POST /api/reload-plugins` re-execs the daemon in place, which is the right
behaviour for yt-dlp's process-global plugin registry. However, `os.execv`
keeps open file descriptors, so the status server's listening socket survives
each reload. Subsequent reloads bind a new listener while the old one stays
bound but has no accepting thread, so after a few reloads `/api/status`
intermittently times out (curl 000) even though `/api/reload-plugins` still
answers.

Fix in getdown: mark the HTTP server socket non-inheritable
(`socket.set_inheritable(False)`) or close it before `os.execv`. Until then,
`sudo systemctl restart getdown` clears the stale listeners.

Status (2026-12-10): reported to the getdown project; no change on this host
because `~/getdown` is read-only for xscrape work. `install-scrapers.sh`
therefore reloads only when plugin files actually changed and does not depend
on `/api/status`.

### Scrape Orchestrator apply can use a stale preview

Queued apply jobs capture the field selection from the preview. If a scraper is
updated while a job is queued, the preview can be stale and the apply re-scrape
returns fields the reviewer never selected. Consider revalidating
performer/tag availability at apply time, or warning when the apply result
contains unselected fields.

### Optional: richer faplane yt-dlp metadata

yt-dlp's generic HTML5 extractor already downloads the site's free
`source.mp4`; a local plugin would only add duration, a cleaner title and the
thumbnail. Deferred until the Faplane metadata scraper settles; it is not a
download blocker.

Paywalled or member-gated sites are not listed here. Their extractor status is
recorded in the package manifests and therefore in
`docs/SUPPORTED-FEATURES.md`; see the community-scraper adoption note in
`AGENTS.md`.

## Non-scraper log findings

These come from Stash/getdown logs but are not xscrape parser failures. Only
items that need a decision or a change are kept; one-off noise belongs in the
archive or is ignored on retry.

- **Transcode failure** on
  `/data/media/Adult/2020/Keep/5463772_RoccoSiffredi Anal Orgy with Horny Euro
  Teens_720p.flv`: ffmpeg reports `[flv] Packet mismatch 134479872 2052 2052`
  for every seek. The file is likely truncated/corrupt; remux or replace it to
  restore previews.
- **Stash panic on `null` script fragment output.** A community script scraper
  that prints `null` still panics `scrapeSingleScene` at
  `resolver_query_scraper.go:213`. Adopted packages return `{}` on a miss, but
  the Stash defect remains for other community scrapers: report/fix upstream,
  and keep `{}` in any new adoption. Recurred on 2026-12-11 at 01:54:22 and
  02:01:48 during `preview scene=600 tier=fallback scrapers=13 deepen=True`.
  Direct GraphQL calls for `NastyClub` and `RealityLovers` return an empty
  scene (`[{"title":null,"date":null}]`) and do not panic, so those adopted
  packages are not the trigger; the `null` comes from another scraper in the
  13-scraper fallback chain. Audit the fallback list for script scrapers that
  still print `null` until the Stash defect is fixed.
- **Adopted NastyClub/RealityLovers log misses at ERROR.** On a title-only
  fallback miss they log `[Scrape / Nasty Club] No scene in the feed matches`
  and `[Scrape / RealityLovers] No scene results` at error level even though
  they return `{}` and the request continues. Consider `log.info` for a miss so
  expected no-matches stop inflating the error counts.
- **Scrape Orchestrator treats a missing image as fatal.** Previews for
  `pornhub`, `pornzog`, `tporn` and `txxx` failed with
  `scraper <id> returned no image: empty` (or `TimeoutError`) while their live
  tests pass; `errors-2026-12-11.log` has 36 such lines. This is an
  orchestrator preview policy, not evidence of a parser regression: skip the
  image-less scraper or allow an image-less preview instead of raising
  `OrchestratorError`.
- **`Int field Duration is string in mappedResult`** appears when one scraper
  in the Scrape Orchestrator chain returns a string duration. Cast it to int in
  that scraper.
- **`availablePackages ... Get "xscrape": unsupported protocol scheme ""`**
  means a package source is configured as a URL with the bare value `xscrape`.
  Set it as a local source path, not a remote URL.
- **Scrape Orchestrator fallback tier** still offers `builtin_autotag` (refused
  outright) and non-fragment community scrapers, producing
  `scraper operation not supported` and script errors. `listScrapers` only
  reports `FRAGMENT`, so filtering on `supported_scrapes` is not enough.
  Suggested fix: drop `builtin_autotag` by id and skip a scraper after
  `ErrNotSupported` instead of retrying it for every scene.
- **Eporner HTTP 429** under rapid multi-scene scraping: `eporner_scraper.py`
  uses `curl -f`, so it reports only exit 22. Consider a short 429/503 backoff
  and a clearer "rate limited" error.
- **Tag creation conflicts on aliases:** `tagCreate ... is used as alias for
  ...` (for example `teen` → `Teen (18–22)`). The scrape and scene update still
  succeed; the orchestrator tag path should resolve an alias to its canonical
  tag instead of issuing `tagCreate`.
- **getdown config deprecation:** `[stash].tag_name is deprecated and will be
  removed; use [stash].tags instead.` Update the config before the next getdown
  release drops the key.
- **getdown ingest API** logs `Ingest API enabled at POST ... (no token set)`
  every restart. It is bound to localhost; set a token if port 7093 is exposed.

## Repository and tooling findings

- **EOF attribution can name the wrong scraper.** `attribute_stash_event`
  reuses the most recent scrape context within 180 s and overwrites the
  `scraper` field even when that context is unrelated, so script EOFs get
  labelled with whichever scraper ran last. Treat `attribution` as a hint:
  keep the guessed scraper inside `attribution` only, or require a
  script-backed context before promoting it. Pending tooling change. Recurred
  in the 2026-12-11 01:00-02:20 window: `RealityLovers` was attached to
  Pornhub and fapnado URLs, `EvilAngel` to a fapnado URL, and `Rule34Video` to
  `https://rule34video.com/video/8382530/:` (a URL that itself 404s). The raw
  Stash lines carry no scraper name, so do not file these as package
  regressions.
- **Vendored extractors drift from official yt-dlp.** Pornhub, RedTube,
  Eporner and TNAFlix join Nuvid, Thumbzilla and others as local copies of
  official extractors. The copies are the point (official adult extractors get
  removed), but a site-side fix in yt-dlp will not reach them automatically.
  Re-check the upstream files when a live extraction regresses and record the
  upstream commit/date in the package README. Pornhub, RedTube, Eporner and
  TNAFlix name yt-dlp 2026.12.06 as their upstream snapshot; Nuvid and
  Thumbzilla still need the same note when next touched.
- **`--plugin-dirs` does not isolate a plugin tree.** yt-dlp still loads the
  user plugin directory (`~/.config/yt-dlp/plugins`) unless `XDG_CONFIG_HOME`
  is redirected or `YTDLP_NO_PLUGINS=1` is set. Comparing a repo plugin against
  upstream with only `--plugin-dirs` loaded a stale installed copy and produced
  false failures (TNAFlix). Use a temporary `XDG_CONFIG_HOME` for repo-only
  runs and `YTDLP_NO_PLUGINS=1` for the official extractor.

## Test-data maintenance

- Refresh targets as sites change; keep `tools/live_targets.toml` overrides on
  real content URLs, not listing pages.
- `kvs/analdin`, `kvs/xgroovy` and `kvs/hdtube` use full scene URLs with their
  slugs; the short `.../videos/<id>/` forms return 403/404 on those sites.
- `steproleplay` keeps `skip_ytdlp = true` until its HLS CDN stops returning
  404 (see Known issues).
- **Deploy before triaging a run.** The harness drives the scrapers installed
  under `/data/stash/config/scrapers/xscrape/`, not the working tree; a fix that
  is only on disk shows up as a failure.
- **Do not run the live suite while plugin modules are mid-write or during a
  yt-dlp upgrade.** A partially saved `yt_dlp_plugins` file changes extractor
  registration for the whole collection, and replacing the venv mid-run
  produces `yt-dlp not found` and import tracebacks that look like extractor
  failures. Finish the edit/upgrade, run the offline suite, reload the getdown
  plugins, then start the run.
- **A getdown reload `409`/`PLUGIN RELOAD deferred` is expected** while
  downloads are running; `install-scrapers.sh` retries and then falls back to a
  systemd restart. Do not treat the 409 alone as a failed deployment.
- **Transient and per-file failures are not regressions.** Pornhub/PRNvids
  embed 403s, `inporn` proxy 503s and per-video CDN errors clear on retry; do
  not change a scraper until the failure repeats.
- **Bogus or stale library URLs** feed the harness. `pornone`'s
  `...-porn-videos-99999/` id is fabricated and hangs until the Stash timeout;
  `qorno` has a `/pornstar/x` placeholder. Clean the library records rather
  than changing the scrapers.

## Suggested order of work

1. Fix the Rule34Video numeric-id shortcut so a title ending in digits falls
   through to the title search, and add a regression test.
2. Run a full live suite to refresh the baseline and cover the packages added
   on 2026-12-11.
3. Re-check the getdown stale-listener fix upstream, and the Scrape Orchestrator
   stale-preview item (both outside this repository).
4. Revisit HQPorner (Cloudflare), xRedWap (egress) and BangBros (Aylo
   catalogue) if a working route, cookie or upstream fix becomes available.
5. Optional: the `faplane` yt-dlp metadata plugin, if the generic result proves
   too thin in practice.

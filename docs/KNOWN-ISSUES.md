# Known issues

These are the live-test failures that are caused by the site, the network
route or an upstream service rather than by an xscrape parser change. They are
tracked as `known_issue_stash` / `known_issue_ytdlp` entries in
`builder/live_targets.toml`, so the daily job reports them separately from
unexpected regressions. Retest an item before treating it as a new regression.
A failure scoped to one action is documented here without a package-wide flag
when flagging the whole package would hide regressions in its other actions;
the entry says so explicitly.

Permanent limitations — paid or member-gated media, and features the site does
not expose — are recorded in the package manifests and therefore in
[SCRAPER-FEATURES.md](SCRAPER-FEATURES.md), not here.

Last verified: 2026-12-13 15:29 (targeted recheck of all flagged packages;
results in `logs/live-tests/known-issues-recheck-2026-12-13/2026-12-13T15-29-01`).

## 12milf — HTTP 429 under repeated runs

`12milf` rate-limits repeated live-test runs with HTTP 429 on both the Stash and
yt-dlp paths. A single daily run usually passes; back-to-back full runs can hit
the limit on the search action, and the local downloader can hit it for the
same scene.

Rechecked 2026-12-12 01:56: both the Stash performer path and the yt-dlp
extractor passed (16.4 s and 4.5 s), so the limit did not trigger on that run.
The rate limit remains possible on back-to-back runs.

Rechecked 2026-12-13 15:29 after a day of repeated targeted runs: the Stash
scene search returned no result and the yt-dlp extractor got HTTP 429 on the
same scene, so both flags are still accurate. A single daily run usually
recovers the next day.

Priority: low (site rate limit).

## xRedWap — egress returns HTTP 503

The configured HTTP proxy returns `CONNECT 503` for the site and a direct
connection times out, so neither the Stash scraper nor the yt-dlp extractor can
load a page. The Stash script can surface
`curl: (22) The requested URL returned error: 503` when the proxy passes the
error through as a response; that is the same egress failure, not a parse bug.
The SOCKS5 route also times out.

FlareSolverr fallback is implemented for Cloudflare/403/429/503 responses (and
for any failure when `XREDWAP_FLARESOLVERR_URL`/`FLARESOLVERR_URL` is set
explicitly), but it does not help while the solver cannot reach the site
either. This stays a documented environment limitation until a working route
exists.

Retested 2026-12-11 21:58: both paths still fail with proxy `CONNECT 503`; the
solver's browser also reports `ERR_TUNNEL_CONNECTION_FAILED` for the same
route. Unchanged.

Rechecked 2026-12-12 01:56: the Stash and yt-dlp paths still fail. The Stash
script returned no scene result after 55.7 s, and yt-dlp reported proxy
`CONNECT 503` after 33.3 s. No route change.

Rechecked 2026-12-13 15:29: unchanged. The Stash path returned no scene result
and yt-dlp reported `Tunnel connection failed: 503 Service Unavailable`.

Priority: medium (environment-dependent).

## PornoTubeguru — Cloudflare challenge not cleared by solver

Both the Stash script and the yt-dlp extractor receive Cloudflare's managed
`Just a moment...` challenge (HTTP 403) for scene pages and search through both
the configured proxy and direct/curl_cffi requests; `chrome`, `safari17_0`,
`chrome124` and `firefox133` impersonation all get the challenge. The script
and extractor both retry through the configured FlareSolverr/Byparr solver,
but the current solver does not clear the challenge for this site within its
budget. This is an anti-bot/solver limitation rather than a parser change;
retest after a solver or egress change before clearing the known flags.

Priority: medium (solver/anti-bot).

## GayHDPorno — Stash edge returns HTTP 403

The Stash path gets HTTP 403 from the site edge on both the search route and
scene pages through the configured egress. The scraper implements the
configured FlareSolverr/Byparr fallback for 403/429/503 responses, but a solver
attempt still receives the same 403 block. Failures have been consecutive
across recent full runs (2026-12-22 through 2026-12-28), sometimes surfacing as
`Scene page has no title` when the block page returns 200-style HTML. This is a
site/egress block rather than a parser regression; rotate the route or wait for
the site edge to clear, then retest before removing the Stash known flag.

Priority: medium (environment-dependent).

## WorldPHQ — Cloudflare/IP block returns HTTP 403

Both the Stash scraper and the yt-dlp extractor get HTTP 403 from the site's
edge on the configured proxy and on direct egress. FlareSolverr reports
`Cloudflare has blocked this request. Probably your IP is banned for this
site`. The scene URL and title search both fail, while the site had passed
intermittently on other days. This is an egress/IP block rather than a parser
change; rotate the proxy/direct route before clearing the known flags.

Rechecked 2026-12-22: the scene URL returned HTTP 403 on both proxy and direct
routes, and a Byparr solve also returned the blocked page.

Priority: medium (environment-dependent).

## HQPorner — Cloudflare challenge returns 403

Both the Stash scraper and the yt-dlp extractor receive a Cloudflare
`Just a moment...` page with HTTP 403. Browser headers do not help and
`curl_cffi` impersonation still gets the challenge. Both paths retry through
`FLARESOLVERR_URL` when the direct request is blocked or returns a challenge
page.

The solver occasionally clears the challenge, but subsequent requests time out
for 60-120 seconds until the service is restarted. The Stash path uses a
45-second cap to stay inside Stash's scraper timeout; the yt-dlp path allows
120 seconds. A recent retest found the solver healthy but the challenge solve
timing out after 60 seconds, and the Stash path reported that timeout as
"FlareSolverr is unavailable". Treat this as an anti-bot/egress block, not a
parser change; retest after a solver restart before filing a regression.

Retested 2026-12-11 21:54-22:20 after a solver restart. Both paths are
intermittent rather than permanently blocked: the Stash path passed in 8 s on
one attempt, while yt-dlp's direct request got 403 and its FlareSolverr retry
did not return a page in the same run. A direct solver request for the scene
did clear the challenge in about 81 s, which is longer than Stash's 45 s cap
but inside the yt-dlp 120 s budget. The solver's Chrome instance also crashes
with `invalid session id` / `tab crashed` on repeated HQPorner attempts, so a
run can fail in a few seconds even though the same request succeeds later.
The result depends on whether the request is challenged and on solver
stability, so both known-issue flags stay.

Rechecked 2026-12-12 after adding solver-clearance replay. Once any solver
request succeeds, the `cf_clearance` cookie and the solver's User-Agent are
stored against the solving proxy and the Stash direct path returns the scene in
about a second without re-solving. A cold solve still takes about 80 seconds,
which exceeds Stash's 45-second solver cap, so an unprepped daily run keeps the
Stash flag; the yt-dlp 120-second path can still solve but remains intermittent
when the solver's browser crashes.

Rechecked 2026-12-12 01:56 on a cold run: the Stash performer path passed in
14.1 s, while yt-dlp still received HTTP 403 in 8.0 s. The split result is the
same intermittent pattern; no flag change.

Rechecked 2026-12-13 15:29 on a cold run: the Stash scene search returned no
result (cold solve still exceeds the cap) and yt-dlp received HTTP 403. Both
flags stay. The stored-clearance replay still works once a solve succeeds.

Priority: medium (environment-dependent).

## Indexxx — Cloudflare challenge does not clear

Indexxx returns the Cloudflare challenge to both direct and proxy requests.
The Stash performer lookup retries through the configured solver, but Byparr
does not return a solved page for `indexxx.com` within the 50-second solver
window (a 95-second manual probe also timed out). The live test reports
`Cloudflare did not clear and the solver is unavailable` after ~58 s, or
`no performer search result` / `no performer result` for the same reason.

Rechecked 2026-12-27: both the performer URL and name path fail; a manual
Byparr request timed out without a response. Treat this as a solver/anti-bot
limitation until the site serves a page again or the solver route changes.

Priority: medium (environment-dependent).

## StepRoleplay — HLS CDN returns 404

Scene metadata scraping works, but the JSON-LD `embedUrl` and the ad-SDK player
behind it return HTTP 404, so `builder/live_targets.toml` sets
`skip_ytdlp = true`. The scene page still returns 200. The yt-dlp extractor
reports the underlying fetch error alongside the failing URL:

```text
Media manifest is unavailable: https://cdn1.<site>/ts/<hash>/ts.m3u8:
Failed to download m3u8 information: HTTP Error 404: Not Found
```

Keep the skip until the CDN serves a manifest again, then remove it and confirm
the extractor resolves formats.

Rechecked 2026-12-12 01:56: the Stash metadata path still passes in 4.3 s and
the yt-dlp skip remains correct.

Rechecked 2026-12-13 15:29: the Stash metadata path still passes and the yt-dlp
skip remains correct.

Priority: low (upstream CDN).

## BoyFriendTV — needs a warm FlareSolverr session

The non-gated proxy clears the age gate, but Cloudflare then challenges the
request. The first solve takes about 85 seconds. The Stash script's solver
window is 120 seconds by default, so a cold Stash scrape can complete;
`BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS` overrides it. Subsequent requests reuse
the named `boyfriendtv` session and return in seconds.

Stash and yt-dlp use separate named sessions (`boyfriendtv` and
`boyfriendtv-ytdlp`) so the concurrent daily harness does not drive two
navigations on one browser tab. Running both on the same named session used to
crash the FlareSolverr browser with `invalid session id: session deleted as
the browser has closed the connection`; the scraper now also recreates a
session once after any browser/tab/connection failure error.

Run the scraper's `--warm <scene url>` mode after a FlareSolverr restart or when
the Stash clearance expires; each client keeps its own session warm after its
first solve. The scraper recreates a dead session once and retries.

Retested 2026-12-11 22:08-22:18 after a solver restart and `--warm`: both
paths pass when run one at a time (Stash in about 10 s, yt-dlp in about 9 s).
The scraper and extractor check `sessions.list` and reuse an established
session instead of recreating it; they now also tolerate a peer creating the
same session concurrently and reuse it.

Rechecked 2026-12-12 with solver-clearance replay: after one successful solve,
the Stash direct path gets the scene in about a second using the stored
`cf_clearance` and the solver's User-Agent; the same egress is required. A cold
solve after the clearance expires still takes about 85 seconds. Use
`--warm <scene url>` to warm the Stash session after a solver restart; a yt-dlp
run warms its own `boyfriendtv-ytdlp` session.

The `sceneByName` target also works again: search results moved to `mtile-x7`
markup and the parser now accepts it, and the live query is the shorter
`white bull` phrase the site indexes.

The performer-name search is a separate path: it posts to
`https://www.boyfriend.tv/searchgate/?q=<name>&contenttype=3`, which the age
gate/Cloudflare answers with HTTP 403 whenever no warm clearance is stored. The
scraper reports that as no result, and the daily harness rotates its single
Stash test between the scene and performer actions, so a run that picks
`performerByName` shows a `fail` for this package. It is not a parser
regression; warm the solver and retest before filing one. Do not flag the whole
Stash path as a known issue, because the scene actions still pass and a
package-wide flag would hide a real scene regression.

Rechecked 2026-12-12 01:56 on a cold run with the old 45-second window: the
Stash search path gave up after 62.7 s and yt-dlp got HTTP 403 in 54.2 s. After
raising the Stash solver window to 120 seconds, a cold `sceneByURL` completed
in 88.8 s and returned the scene, so the Stash path no longer needs a warm
session to succeed. The Stash known-issue flag is removed and the per-package
live-test timeout is raised to 120 seconds; the yt-dlp flag stays because its
direct request still gets 403 on cold runs. Warm the session when a preview
must return quickly.

Deep-dive 2026-12-17: the recurring Stash search failures on cold runs were a
concurrent-session race, not a parser issue. Running the Stash search and the
yt-dlp scene scrape at the same time on the single `boyfriendtv` session
navigated one browser tab twice and crashed it (`invalid session id: session
deleted as the browser has closed the connection`), after which both sides
returned a miss or 403. Stash and yt-dlp now use separate named sessions
(`boyfriendtv` and `boyfriendtv-ytdlp`), tolerate a concurrent session create,
and recreate a session once after browser/tab/connection failures. The live
harness runs the two BoyFriendTV halves sequentially (`sequential = true`, Stash
timeout 180 s) so two cold solves do not contend. FlareSolverr also needs room
under `/tmp` (each named Chrome session keeps roughly 100-130 MiB of profile
there): the local solver container had a 256 MiB `/tmp` tmpfs that filled up
and crashed both tabs; it was recreated with `size=1g`, and `docs/SOLVERS.md`
now documents the requirement. Cold sequential retest on 2026-12-17 14:11
(`logs/live-tests/bf-sequential-2026-12-17/2026-12-17T14-11-04`) passed both
halves: Stash `performerByName` `Adrian Hart` in 121.8 s and yt-dlp scene in
96.2 s. Performer/search image URLs on `cc.bftv.tv` and `cc.boyfriendtv.*` are
also rewritten to the public `cc.boyfriendtv.com` host, so Stash no longer logs
HTTP 403 warnings when setting performer images. The package now routes all 18
BoyFriendTV domains (the original 9 plus `boyfriendtv.com`, `boyfriendtv3.com`,
`bftv.gay`, `boyfriendtv.im`, `boyfriendtv.xyz`, `boyfriendtv.xxx`,
`boyfriendtv.info`, `boyfriendtv.me` and `boyfriendtv.ws`) for scene, embed,
performer and creator URLs.

Priority: medium (anti-bot timing).

## Partial-title scene searches — site search limits

Audited 2026-12-13 against all 115 installed scene scrapers with a title
action. For each package a real scene URL was scraped through that scraper to
get its canonical title, then head, middle, tail and short-head fragments were
submitted through Stash's scene-name scrape and compared with the expected
scene. The `Partial title` column in
[SCRAPER-FEATURES.md](SCRAPER-FEATURES.md) marks each package, and the raw
data is under `logs/partial-titles/20261213-175036/`.

The packages below return the full-title match but did not resolve at least one
partial fragment to the expected scene. This is a search limitation, not a
parser regression; a full title or filename still scrapes correctly.

**Site search does not return the scene for partial phrases (24):** 12MILF,
Beeg (tag search only), BiGuysFuck, FetishShrine, avexxx, bdsmhole,
pornicom, sleazyneasy, trahkino, KinkyTom, ManyVids, MyVidster,
Nuvid, PimpBunny, PornMegaload, RoccoSiffrediFilms, StepRoleplay, TheFantazy,
XXXBunker, Xfeed, YouPorn, YouSexMe, ZenPorn, xHamster.

**Result selection needs the same word-coverage matcher used by RedTube (23):**
01Tube, Aznude, BurningAngel, DefineBabe, EastBoys, Eporner, FapHouse, Fuxxx,
GayHDPorno, HotGuysFuck, 3movs, analdin, babestube, porngem,
xozilla, Kink, MyPervyFamily, PornHat, PornZog, TeenTuber, WapBold, XVideos,
YouJizz. In these cases the expected scene is in the site's search results but
the scraper's exact/prefix matcher falls back to a different hit. Applying the
RedTube word-coverage score selects the right scene for 42 of the 50 affected
fragments; the rest are ambiguous two- or three-word fragments that also match
shorter titles.

Priority: medium for the matcher group (wrong scene can be attached to a file),
low for the rest (the lookup returns a miss or another result rather than a
parse failure).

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

Latest full run (2026-12-10 16:04:16): **174 passed, 0 failed, 6 known
issues, 1 skipped** across 107 package/site tests. The known issues are
BangBros (Aylo catalogue rejects its release ids), two xRedWap egress
failures, two HQPorner Cloudflare failures and a transient 12milf HTTP 429;
the skip is `steproleplay` yt-dlp (HLS CDN 404). This run follows the deploy
of the FlareSolverr fallbacks and the Aylo-family/performer work, so the
installed scraper and plugin trees match the working copy. No unexpected
package failure is currently open.

The scheduled 04:17 run (97 package/site tests) reported two Pornhub/PRNvids
embed 403s; both passed in the 16:04 run, confirming the documented transient
egress behaviour rather than a regression. The 00:55 pre-dawn failures
(`fuxxx`, `iafd`, `kvs/sleazyneasy`, `pornslash`, `pornzog`, `stiefmutter`,
`zenporn`) also all pass in the 16:04 run. The log collector was restarted on
2026-12-11 00:16, so the script-EOF attribution change is active, and
code-drift detection in `start` has since been implemented (see Repository and
tooling findings).

A live interactive orchestration session on 2026-12-10 23:32-23:46 produced
recurring Scrape Orchestrator fallback errors, an Eporner HTTP 429 burst and
six unattributed script EOFs. None of these are new package regressions: the
latest full run still has zero unexpected failures, and the same noise is
already tracked under Non-scraper log findings and Repository and tooling
findings. The old community `AnalVids` scraper has since been replaced by an
xscrape package with both fragment operations (see Added capabilities); the
remaining `builtin_autotag` fallback error is tracked below.

A second interactive session on 2026-12-11 00:03-00:26 reproduced the same
fallback noise plus a Stash core panic: `scrapeSingleScene` returns
`Internal system error. Error <runtime error: invalid memory address or nil
pointer dereference>` whenever a script fragment scraper outputs JSON `null`.
`NastyClub` and `RealityLovers` both triggered it at
`resolver_query_scraper.go` line 213. Both community scrapers have since been
adopted as first-party xscrape packages that return `{}` on a miss, so they no
longer hit the panic; the underlying Stash defect remains for other community
scrapers. The same session extended the literal `{url}` failures to
`Rule34Video`. Details are under Non-scraper log findings.

The interactive session continued through 00:51. The same fallback noise
recurred: 24 each for `KinkMen`/`KinkTrans`/`pornolab`, 27 YouPorn and 24
Rule34Video `{url}` literal errors, and 78 `could not unmarshal ... EOF` lines
again labelled `YouPorn` by the known false attribution. No live-test package
regression appeared. One first-party action bug did: SexyHub's title-only
`sceneByQueryFragment` raises `Operation sceneByQueryFragment failed: 'id'`
because it does not apply the `fragment['id']` guard used by the shared Aylo
dispatcher. It is recorded below. Per the community-scraper adoption standing
order, Rule34Video, YouPorn and pornolab are adopted, KinkMen and KinkTrans
are covered by the existing `kink` package, and no community copy was
patched. As of 2026-12-11 00:53 the scheduled 04:17 full run has not started
yet, so the 16:04 run remains the baseline.

## Live failures to fix

No live-test package failure is open as of the 2026-12-10 16:04:16 full run.
One untested first-party action bug is recorded here. Add new repeated failures
with the package, type, target URL, decisive error line and whether the
installed copy matches the tree; move the entry to
the archive once it is fixed and verified.

### SexyHub — sceneByQueryFragment fails on title-only fragments (2026-12-11)

The first-party `sexyhub` script calls the community
`AyloAPI.scene_from_fragment`, which reads `fragment['id']` for a debug log
line. Stash omits `id` for title-only query fragments, so the call raises
`KeyError: 'id'`; the package catches it and logs
`[Scrape / Sexy Hub] Operation sceneByQueryFragment failed: 'id'`, then returns
`{}`. Observed at 2026-12-11 00:50:03. The eight Aylo-family packages that use
the shared `_xscrape_aylo` dispatcher already add an empty `id` before calling
`AyloAPI`; the earlier 2026-12-10 15:23 failures for those sites predate that
guard. SexyHub has its own dispatch and missed the workaround.

Action: add `fragment.setdefault('id', '')` before `scene_from_fragment` (or
route SexyHub through `_xscrape_aylo`) and cover a title-only fragment in
`sexyhub/tests`. The daily suite does not exercise `sceneByQueryFragment`, so
this stays open despite the 16:04 run having zero unexpected failures.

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

## Added capabilities

### YouJizz package (2026-12-11)

New first-party script package for `youjizz.com` (the site had no Stash
scraper at all, local or community). Scene URL/name/fragment/query-fragment
actions read the schema.org `VideoObject` block for title, date, duration and
thumbnail and the `div.tag-list` for tags. `/videos/embed/<id>` URLs, including
bare ids in filenames, are resolved through the embedded title and the site
search.

YouJizz no longer exposes usable performer profiles (`/pornstars` renders an
empty directory and scene pages do not link models), and scene pages carry no
studio, group or gallery fields, so only scene actions are declared. There is
also no `Thumbnail`/duration gap: both come from the JSON-LD.

yt-dlp's bundled `YouJizzIE` handles media (`--simulate` returned 720p), so no
local plugin is shipped. Verified 2026-12-11 through GraphQL for
`scrapeSceneURL`, `scrapeSingleScene` by title, an embed-URL fragment and a
miss, plus `live_plugin_tests.py`; offline tests: `youjizz/tests`.

### YouPorn package (2026-12-11)

Adopted the community `YouPorn` scraper as a first-party script package. It
replaces the XPath YAML that declared `sceneByQueryFragment` with
`queryURL: "{url}"` (the literal `%7Burl%7D` failure) and adds capabilities the
community copy never had: scene URL/name/fragment/query-fragment with a title
search, and performer URL/name/fragment actions with biography fields.

Scenes read the schema.org `VideoObject`/`ImageObject` graph for title,
details, date, duration and image, plus the categories wrapper for studio,
cast and tags. Performers read the `li.info-stat` pairs (aliases, birthdate,
birth place, ethnicity, hair, measurements, height in cm, weight, tattoos,
career length) and the avatar. A miss returns `{}`.

No local yt-dlp plugin: the bundled `YouPorn` extractor was tested with
`YTDLP_NO_PLUGINS=1` on the sample target (720 s, 720p) and works. The
community directory was moved to `/root/.stash/scrapers-disabled/YouPorn` and
the index reloaded. Verified 2026-12-11 through GraphQL for `scrapeSceneURL`,
`scrapeSingleScene` by title, `scrapePerformerURL` and
`scrapeSinglePerformer`, plus `live_plugin_tests.py`; offline tests:
`youporn/tests`.

### PornoLab package (2026-12-11)

Adopted the community `pornolab` script as a first-party package with explicit
`--stash` operations. It covers scene URL/fragment/query-fragment and
`groupByURL`, returns `{}` on a miss, and parses the Russian label/value post
fields (title, description, year, duration, studio, code, director, site URLs,
genre, cast) with shared tag normalisation.

The tracker has no performer pages and its search needs a logged-in session,
so no performer or name actions are declared, and title-only fragments return
`{}`. There is no free media endpoint (release content is behind tracker
downloads), so no yt-dlp extractor is shipped. The community directory was
moved to `/root/.stash/scrapers-disabled/pornolab` and the index reloaded.

Verified 2026-12-11 through GraphQL (`scrapeSceneURL`, `scrapeSingleScene`,
`scrapeGroupURL`) and `live_plugin_tests.py`; group output is a `ScrapedMovie`
with a string duration. Offline tests: `pornolab/tests`.

### AnalVids / PissVids / BustyWorld package (2026-12-11)

Adopted the abandoned community `AnalVids` scraper as a first-party xscrape
package. The rewrite covers `analvids.com`, `pissvids.com` and
`bustyworld.com` with scene URL/name/fragment/query-fragment scraping,
performer URL/name/fragment scraping, normalised tags, production-code
extraction and a direct-MP4 yt-dlp extractor.

The old community copy only declared `sceneByFragment`; Stash's
`scrapeSingleScene` reads `sceneByQueryFragment`, so it failed with
`scraper operation not supported` even though `listScrapers` reported
`FRAGMENT`. The package now declares both. The community directory was moved
to `/root/.stash/scrapers-disabled/AnalVids` (outside the scrapers tree) and
the scraper index reloaded, leaving a single `analvids` entry with
`FRAGMENT`, `NAME` and `URL`.

Verified 2026-12-11 through GraphQL (`scrapeSingleScene` by title, by URL and
`scrapeSinglePerformer`) plus `yt-dlp --simulate` for all three hosts. Offline
tests: `analvids/tests`.

### Nasty Club package (2026-12-11)

Adopted the community `NastyClub` scraper as a first-party script package
covering `nastyclub.com`/`nasty.club`, `bangvan.com`, `cuckold.xxx`,
`homemade.xxx`, `mature.club` and `pickup.club`. It implements scene URL,
name, fragment and query-fragment actions, resolves the channel studio from
the per-channel CSV feeds, and falls back to the scene page when a scene has
left the feed. Tags go through `xscrape_common.tags`; the fragment miss path
returns `{}`, so it no longer triggers the Stash null-output panic.

The community directory was moved to
`/root/.stash/.community-backup/NastyClub` (and copied to
`.community-backup/NastyClub` in this repository) before the scraper index was
reloaded. Verified 2026-12-11 through GraphQL by URL and title and via
`live_plugin_tests.py`; offline tests: `nastyclub/tests`.

### RealityLovers package (2026-12-11)

Adopted the community `RealityLovers` scraper as a first-party script package
covering `realitylovers.com`, `playgirlstories.com`, `tsvirtuallovers.com` and
`wearecrazy.com`. It adds performer name and fragment search on top of the
community package's performer URL action, uses the shared engine JSON API for
scene and actor details, normalises tags and returns `{}` on a fragment miss.

The community directory was moved to
`/root/.stash/.community-backup/RealityLovers` (and copied to
`.community-backup/RealityLovers` in this repository). Verified 2026-12-11 by
URL and title for scenes, by URL and name for performers, and via
`live_plugin_tests.py`; offline tests: `realitylovers/tests`. Height and weight
are emitted as strings because Stash's `ScrapedPerformer` struct requires
strings for those fields. During the 00:43-00:44 install window Stash logged
the old community path as missing and one numeric `ScrapedPerformer.height`
error under the lowercase `realitylovers` id; the installed and working-tree
package cast both fields to strings and post-reload GraphQL checks passed.
Treat those lines as the pre-reload community copy unless they recur.

### Rule34Video package (2026-12-11)

Adopted the community `Rule34Video` scraper as a first-party script package
covering scene URL/name/fragment/query-fragment and artist URL/name/fragment
actions. It reads the redesigned KVS `flashvars` object first (media URLs,
categories, tags, models, preview, duration and date), keeps the old
`.col`/JSON-LD markup as a fallback, filters download-link noise out of tags,
and returns `{}` on a fragment miss.

The site is behind DDoS-Guard. The package accepts a browser cookie header
through `RULE34VIDEO_COOKIES`/`RULE34VIDEO_COOKIE` and an optional
`RULE34VIDEO_FLARESOLVERR_URL`/`FLARESOLVERR_URL`. The reported live URL works
through the configured proxy; scene, search, fragment and artist actions were
verified with the real page.

A local yt-dlp plugin replaces the bundled extractor's pre-redesign parser: it
reads `video_url`/`video_alt_url*` from `flashvars`, keeps the download links
as a deduplicated fallback, and adds Referer/Origin headers. `yt-dlp
--simulate` on the sample resolves 360p/480p/720p/1080p MP4s. Offline tests:
`rule34video/tests`.

## Capability gaps

### Community scraper adoptions (2026-12-11)

The 2026-12-11 triage found five community scrapers still producing errors.
Per the standing order, none were patched in place; all five are now resolved:

| Community scraper | Observed error | Status |
| --- | --- | --- |
| `YouPorn` | literal `{url}` in query-fragment search; 27 errors | adopted (see Added capabilities) |
| `Rule34Video` | literal `{url}` in query-fragment search; 24 errors | adopted (see Added capabilities) |
| `KinkMen` | `scraper operation not supported`; 24 errors | covered by the existing `kink` package; community copy moved out and index reloaded |
| `KinkTrans` | `scraper operation not supported`; 24 errors | covered by the existing `kink` package; community copy moved out and index reloaded |
| `pornolab` | `scraper operation not supported`; 24 errors | adopted (see Added capabilities) |

Each adoption shipped the full package layout (manifest, README, tests,
`normalise_tag_list`, live target) and moved the community copy out of the
scraper tree before the index reload. Nothing remains open here.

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

### Missing yt-dlp extractors (audited 2026-12-11)

The remaining packages without a local extractor fall into two groups; none
is an open gap that a plugin can close today:

- **Member-gated media (no free full-video endpoint):** the Aylo family
  (`BangBros`, `Brazzers`, `CzechHunter`, `GayWire`, `LetsDoeIt`, `Mofos`,
  `MyPervyFamily`, `RealityKings`, `TouchMyWife`, `WhyNotBi`), `SexyHub`,
  `NastyClub`, `RealityLovers` and `loyalfans`. SexyHub's Aylo API exposes
  only `videos.mediabook` with `isMemberUnlocked: false`; NastyClub's public
  page exposes only `*_trailer1080.mp4`; RealityLovers' API exposes only
  `trailerUrl`. BangBros is additionally blocked by the Aylo catalogue
  rejection above.
- **Metadata-only or generic coverage:** `adultfilmindex` and `iafd` are
  databases with no media; `faplane` and `gayhdporno` expose a direct MP4 that
  yt-dlp's generic HTML5 extractor already resolves. On 2026-12-11 the faplane
  sample resolved to the site's `source.mp4` (title, no duration/height), and
  `gayhdporno.com` returned HTTP 500, so there was nothing to test.

`kink`, `porntry` and `yousex` ship extractors. PornTry downloads the page's
480p/720p `get_file` MP4s. YouSex reads the site's embedded-player
configuration and resolves the XVideos HLS variants (360p/480p/720p) and MP4.
Kink exposes only the 1080p SFW trailer to signed-out sessions, so its
extractor emits the trailer and warns that the full scene needs a membership;
entitled `video.sources` are used when member cookies are supplied.

YouPorn needs no local plugin: the bundled extractor was verified on
2026-12-11. A small `faplane` plugin could add duration/title/thumbnail on top
of the generic result, but it is deferred while the metadata scraper is being
revised; it is not a download blocker.

### Performer catalogue audit (completed 2026-12-10)

The eleven packages below were audited for performer routes and indexes. This
closes the "missing performer support" item; do not re-audit these sites unless
their markup changes.

Implemented:

- `aznude` now has `performerByURL`, `performerByName` and
  `performerByFragment`. Celebrity pages live at
  `/view/celeb/<letter>/<slug>.html` and are browsable at `/browse/celebs/`.
  The public search JSON also returns birthday, country, ethnicity, hair and
  alias fields for name lookups.
- `vip4k` now has `performerByName` and `performerByFragment`. `/en/models/name`
  is a paginated A-Z model index with names and photos; cards link to the
  signup form, so there is no `performerByURL`.
- `xxxbunker` now has `performerByName` and `performerByFragment`. The
  `/pornstars` A-Z index supplies names and photos; each entry links to a
  `/search/<name>` video listing, not a profile, so there is no
  `performerByURL`. Proxied requests can hit a reCAPTCHA traffic-verification
  page, which the scraper reports as an error.

Ruled out (no performer catalogue):

- `alohatube`: `/pornstar.html`, `/new/pornstar` and `/top/<n>/pornstar` are
  video tag listings; cards redirect to partner sites.
- `myvidster`: `/pornstars`, `/models`, `/actors` and `/stars` are
  tag/collection pages on a bookmarking service.
- `teentuber`: performer/channel routes return 404/410 and scenes have no cast
  links.
- `thefantazy`: `/pornstars`, `/models`, `/actors`, `/actresses` and `/stars`
  return 404; `/channels` lists studios/content channels only.
- `wapbold`: model/performer routes return 404 on both `.com` and `.net`; it
  aggregates XVideos embeds.
- `xfeed`: `/pornstars`, `/models`, `/actors`, `/actresses` and `/stars` are
  video tag listings; `/pornstar/<name>` and similar paths return an empty
  generic listing. Scenes expose only uploader nickname and tags.
- `xredwap`: no performer routes, and the host currently returns proxy CONNECT
  503 / direct timeout.
- `yousex`: performer routes return 404; the site only links out to
  third-party pornstar directories.

`faplane` and `vidzx` now resolve scene performers as a best-effort side effect
of their script scene actions (2026-12-11). Neither site publishes an explicit
scene-to-model link, and the video API's `performers` list is always empty, so
the scraper extracts model names from the scene title/description and attaches
them only when `/api/v1/models/<slug>` returns an exact name match. Faplane
descriptions usually name the talent, so about half of sampled scenes attach
performers. VidZX titles and descriptions are anonymised, so attachment almost
never fires there; its explicit performer actions still work. A verified
scene-to-model relation is not available from either site.

### Gallery coverage

`tools/live_plugin_tests.py` now exercises `galleryByURL` in addition to the
package's scene/performer test, and derives the gallery target from the scene
URL when it matches the package's `gallery_urls` (Aylo galleries share the
scene URL). `SexyHub` is the only package with gallery actions; it passed the
new gallery test on 2026-12-11 (`danejones.com/scene/4218491/...`). Group
coverage is likewise active for `adultfilmindex`, `iafd` and `pornolab`.

### Scrape Orchestrator apply can use a stale preview

Queued apply jobs capture the field selection from the preview. If a scraper is
updated while a job is queued, the preview can be stale and the apply re-scrape
returns fields the reviewer never selected. Consider revalidating
performer/tag availability at apply time, or warning when the apply result
contains unselected fields.

## Non-scraper log findings

These come from Stash/getdown logs but are not xscrape parser failures. They
are recorded here so they are not lost.

- **BangBros Aylo rejection** — see Known issues.
- **Transcode failure** on
  `/data/media/Adult/2020/Keep/5463772_RoccoSiffredi Anal Orgy with Horny Euro Teens_720p.flv`:
  ffmpeg reports `[flv] Packet mismatch 134479872 2052 2052` for every seek.
  The file is likely truncated/corrupt; remux or replace it to restore
  previews.
- **~~YouPorn and Rule34Video `{url}` literal~~ (resolved 2026-12-11).**
  Both community XPath scrapers declared `queryURL: "{url}"` for
  `sceneByQueryFragment`, so a title-only fragment requested the literal
  `%7Burl%7D` (27 YouPorn and 24 Rule34Video occurrences that day). Both are
  now first-party script packages with real search URLs; see Added
  capabilities.

- **Stash panic on `null` script fragment output (2026-12-11).** A fragment
  script scraper that prints `null` (the py_common default for "no match")
  makes `scrapeSingleScene` panic at
  `internal/api/resolver_query_scraper.go:213` while sorting
  `ret[i].Tags`. `ScrapeSingleScene` stores the typed-nil `*models.ScrapedScene`
  in a `ScraperContent` interface, so `marshalScrapedScenes` cannot filter it
  and appends a nil scene. NastyClub at 00:21:05, 00:23:31 and 19:45:50, and
  RealityLovers at 00:23:33, logged "No scene/No results" and then the panic.
  Direct GraphQL reproductions on 2026-12-11 confirmed both:
  `scrapeSingleScene(source: {scraper_id: "NastyClub"},
  input: {scene_input: {title: "zzzz no such scene qwerty"}})` and the same
  with `scraper_id: "RealityLovers"` both returned
  `Internal system error. Error <runtime error: invalid memory address or nil
  pointer dereference>`.
  **Resolved for these two on 2026-12-11** by adopting them as xscrape
  packages that return `{}` instead of `null` (see Added capabilities); both
  now return an empty scene and the Scrape Orchestrator filters it out. The
  Stash defect itself remains and still affects other community script
  scrapers, so report/fix it upstream or ensure any adopted scraper uses `{}`
  on a miss.
- **`Int field Duration is string in mappedResult`** appears when one scraper
  in the Scrape Orchestrator chain returns a string duration. Cast it to int in
  that scraper.
- **`availablePackages ... Get "xscrape": unsupported protocol scheme ""`**
  means a package source is configured as a URL with the bare value `xscrape`.
  Set it as a local source path, not a remote URL.
- **Other community scraper batch errors** (AdultEmpire, AdultPrime,
  BBWHighway, BoundHeat) are API/search failures in community
  packages, not xscrape. They cluster around bulk scans and look like rate
  limits/auth or changed APIs. `AnalVids` was adopted as an xscrape package on
  2026-12-11, so it no longer belongs in this list.
- **JellyfinSync** logged `name '_cover_import_error' is not defined` once. It
  did not recur after the Stash restart; reload the plugin if it returns.
- **Performers Toolkit** emits a `datetime.utcnow()` deprecation warning on
  every call (295 times in the last day). Plugin hygiene, not a scrape failure.
- **ThePornDB** returned HTTP 422 thirteen times during a bulk scan. It is a
  remote provider/plugin issue; no xscrape scraper is involved.
- **Scrape Orchestrator** fallback tier still includes scrapers that advertise
  `FRAGMENT` but cannot satisfy `scrapeSingleScene`. `builtin_autotag` is
  refused outright (`cannot use scraper builtin_autotag as a fragment
  scraper`), and `FileMetadata`, `KinkMen`, `KinkTrans`, `pornolab` and similar
  community scrapers fail with `scraper operation not supported` or script
  errors. `listScrapers` only reports `FRAGMENT`, so filtering on
  `supported_scrapes` alone is not enough. Recurred on 2026-12-10 at 20:28,
  20:30, 23:32, 23:38, 23:41 and 23:44, and on 2026-12-11 at 00:03, 00:09,
  00:23:29, 00:25:27/00:25:29 and throughout 00:36-00:50 (24 each for
  `KinkMen`, `KinkTrans` and `pornolab` in the day's log).
  **AnalVids is resolved** (2026-12-11): it is now a first-party package that
  declares both `sceneByFragment` and `sceneByQueryFragment`, and its GraphQL
  fragment scrape succeeds. The 00:03/00:09 AnalVids errors predate its 00:24
  install; none appear after the reload. Suggested fix: drop `builtin_autotag`
  by id from the fragment/fallback tiers, and skip a scraper once it returns
  `ErrNotSupported` instead of retrying it for every scene. Under the
  community-scraper adoption standing order, `KinkMen`, `KinkTrans` and
  `pornolab` should be adopted as xscrape packages; that work is pending and
  their community copies remain untouched.
- **Eporner HTTP 429 burst** on 2026-12-10 23:33-23:46 while the orchestrator
  walked the fallback tiers for several scenes. Six searches for different
  titles returned `curl: (22) The requested URL returned error: 429`; the
  identical query repeated two minutes later was still throttled
  (23:44:33/23:46:19). The Eporner Stash test passes in the 16:04 full run, so
  this is a site rate limit under rapid multi-scene scraping, not a parse
  regression. `eporner_scraper.py` uses `curl -f`, so it reports only exit 22
  and does not distinguish 429 from other HTTP failures or back off between
  attempts. Consider a short (1-2 s) retry with backoff on 429/503 and a
  clearer "rate limited" error. Reload/retest pending.
- **EvilAngel/Altwolia release-date lookups** log
  `Unable to read release date for <clip> on '<site>': Index all_scenes does
  not exist` as INFO. The installed community `Altwolia/scrape.py` already
  matches `.community-backup/Altwolia-scrape.py.patched3` and deliberately
  treats a missing Algolia index as a soft failure; the scene scrape still
  succeeds. Ignore these lines unless the surrounding scrape fails.
- **Deleted scenes**: Stash logs `sceneSaveActivity id ... does not exist` and
  `sceneAddPlay ... FOREIGN KEY constraint failed` when a plugin acts on a
  scene whose file was deleted during the same scan. This is state cleanup,
  not a scraper error.
- **Image hotlinks**: `cdn.adultfilmindex.com` returns 418, `iafd.com` returns
  403 and `*.mjedge.net` returns 403/404 for Stash's image cache. These are
  CDN anti-hotlink responses; metadata scraping succeeds.
- **SexyHub/AyloAPI** writes `DEBUG op=...` lines to stderr, which Stash
  records as errors. The scrape still succeeds; the helper should log at debug
  level or support a quiet mode.
- **getdown ingest API** logs `Ingest API enabled at POST ... (no token set)`
  every restart. It is bound to localhost; set a token if port 7093 is exposed.
- **RedTube empty downloads:** 13 RedTube downloads failed with
  `ERROR: The downloaded file is empty`, while other RedTube URLs succeeded in
  the same period. This looks per-video/CDN rather than an extractor-wide
  failure; retry the URL and check the selected format before changing the
  scraper.
- **Beeg cover cache 404:** Stash logged
  `Could not cache thumbnail for https://beeg.com/-0562581717318952:`. The
  trailing colon is not part of the scraper's `thumbs.externulls.com` image URL,
  so this is cover/URL cleanup rather than a Beeg metadata failure.
- **getdown config deprecation:** `[stash].tag_name is deprecated and will be
  removed; use [stash].tags instead.` Update the getdown config before the next
  getdown release removes the key.
- **Tag creation conflicts on aliases:** the 2026-12-10 log has 64
  `tagCreate ... is used as alias for ...` errors (17 on 12-07, none on 12-08
  or 12-09), for example `teen` → `Teen (18–22)` and `dp` →
  `Double Penetration (DP)`. The scrape and scene update still succeed. The
  Scrape Orchestrator tag path should resolve an alias to its canonical tag
  (or treat this response as informational) instead of issuing `tagCreate`.
- **TPorn per-video CDN 403:** the same `tporn.xxx` scene failed three getdown
  attempts on 2026-12-09 with `unable to download video data: HTTP Error 403:
  Forbidden`, while the daily yt-dlp check passes with its own target. Treat as
  a per-video/CDN egress failure; retry before changing the extractor.
- **Stash queue backlog** produces long `Stash busy ... backing off` stretches
  during bulk scans. This is throughput, not an error.
- **Darknessporn origin `521`** was returned twice on 2026-12-10 (20:28, 20:31)
  for library search URLs, while the 16:04 live test passed. Cloudflare reports
  `521` when the origin is down; retry before treating it as a scraper bug.

## Repository and tooling findings

- **Collector code-drift detection (implemented 2026-12-11).** A long-running
  collector previously kept executing the code loaded when it started, because
  `start` refused to launch whenever a collector was alive. The collector that
  had been running since 2026-12-08 03:02 predated the 2026-12-10 01:52
  attribution change, so EOF events carried no `attribution` object. `start`
  now hashes `tools/scraper_logs.py` into `logs/collector.code` and restarts the
  collector when the digest differs; `status` reports `code: current` or
  `code: stale`. If a restart cannot stop the old process it refuses to spawn a
  second collector. Restarted manually at 2026-12-11 00:16; the running copy is
  current. Future tooling changes are picked up by the two-minute cron `start`.

- **EOF attribution can name the wrong scraper (2026-12-11).** At 00:24:14,
  00:24:18, 00:26:12 and 00:26:23 the collector labelled `could not unmarshal
  json from script output: EOF` as `YouPorn`, carrying a Pornhub URL. The same
  false label recurred through 00:51:46; `errors-2026-12-11.log` contains 78
  such YouPorn-labelled EOF lines. YouPorn is an XPath YAML scraper and cannot
  produce script output, so the label is a false positive from
  `attribute_stash_event`: it reuses the most recent scrape context within
  180 s and overwrites the `scraper` field even when that context is unrelated.
  The raw Stash log has no scraper name on these lines. Treat `attribution` as
  a hint, and consider keeping the guessed scraper only inside `attribution`
  (not overwriting `scraper`) or requiring a script-backed context before
  promoting it. Pending tooling change; do not file these as YouPorn
  regressions.

- **Collector script-EOF counts after the restart.** Two EOFs at 00:03:49 and
  00:04:16 remained unattributed because no scrape context was within the
  window. That is expected for idle/batch script deaths; the rest of the burst
  acquired the false YouPorn attribution above.

- **Vendored extractors drift from official yt-dlp.** Pornhub, RedTube,
  Eporner and TNAFlix join Nuvid, Thumbzilla and others as local copies of
  official extractors. The copies are the point (official adult extractors get
  removed), but a site-side fix in yt-dlp will not reach them automatically.
  Re-check the upstream files when a live extraction regresses and record the
  upstream commit/date in the package README. The four audited copies
  (Pornhub, RedTube, Eporner, TNAFlix) name yt-dlp 2026.12.06 as their upstream
  snapshot; Nuvid and Thumbzilla still need the same note when next touched.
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
- `12milf` is tracked as a known issue for HTTP 429 rate limits during repeated
  test runs; both Stash and yt-dlp paths are affected when the site is
  throttling. It passed both paths in the 15:58 full run, so the throttle only
  appears under repeated ad-hoc runs.
- The 15:58 full run is the current baseline and includes 14 checks that the
  15:12 run did not: the ten Aylo-family Stash sites and the `kink`, `manyvids`,
  `porntry` and `yousex` yt-dlp extractors. Compare future runs against 107
  package/site tests, not the earlier 97.
- `inporn` hit a transient proxy CONNECT 503 during a repeated run. The yt-dlp
  retry backs off twice before reporting a failure.
- Re-run `python3 tools/live_plugin_tests.py --dry-run` after changing URL
  patterns or targets.
- **Deploy before triaging a run.** The harness drives the scrapers installed
  under `/data/stash/config/scrapers/xscrape/`, not the working tree; a fix that
  is only on disk shows up as a failure.
- **Pornhub embed 403s are transient on this egress.** When the exit IP is
  challenged the request fails before parsing, and later attempts succeed.
  Retest before filing a regression; no extractor change is needed.
- **Do not run the live suite while plugin modules are mid-write.** A partially
  saved `yt_dlp_plugins` file can change extractor registration for the whole
  collection and produce unrelated failures. Finish the edit, run the offline
  suite, then start the live run.
- **Do not run the live suite during a yt-dlp upgrade.** Replacing the binary or
  site-packages in the getdown venv mid-run produces `yt-dlp not found` and
  import tracebacks that look like extractor failures. Wait for the upgrade to
  finish, run `/home/jared/getdown/.venv/bin/yt-dlp --version`, reload the
  getdown plugins, and only then start the suite.
- **A getdown reload `409`/`PLUGIN RELOAD deferred` is expected** while
  downloads are running; `install-scrapers.sh` retries and then falls back to a
  systemd restart. Do not treat the 409 alone as a failed deployment.
- **Bogus or stale library URLs** feed the harness. `pornone`'s
  `...-porn-videos-99999/` id is fabricated and hangs until the Stash timeout;
  `qorno` has a `/pornstar/x` placeholder. Clean the library records rather
  than changing the scrapers.

## Suggested order of work

1. Gallery coverage is exercised by the live harness as of 2026-12-11
   (`galleryByURL` resolves its target from the scene URL for Aylo galleries;
   SexyHub passes). Group coverage is active for `adultfilmindex`, `iafd` and
   `pornolab`.
2. Scene-to-performer attachment for `faplane` and `vidzx` is implemented as
   best-effort name matching (2026-12-11). VidZX remains data-limited because
   its titles and descriptions are anonymised; no further scraper change can
   recover performers there without a site-side relation.
3. Optional: a dedicated `faplane` yt-dlp plugin for duration/title/thumbnail
   on top of the working generic HTML5 result, once its metadata scraper
   revision settles. Re-check `gayhdporno` (HTTP 500 on 2026-12-11) before
   deciding there.
4. Revisit HQPorner (Cloudflare), xRedWap (egress) and BangBros (Aylo
   catalogue) if a working route, cookie or upstream fix becomes available.
5. Re-check the getdown stale-listener fix upstream; the Scrape Orchestrator
   stale-preview item needs a change in the installed plugin, which is not
   part of this repository.

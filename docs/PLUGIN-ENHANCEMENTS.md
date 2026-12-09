# Plugin enhancement backlog

This is the living output of the daily live test plan. It records failures
that are not just stale test data, plus capability gaps that would make the
collection more useful in normal Stash and yt-dlp use.

The authoritative run data is the newest **complete full run** under
`logs/live-tests/`. Do not rely on `logs/live-tests/latest` on its own: it
follows the most recent invocation, including single-package retests and runs
still in progress. This document is the human triage layer on top of that full
run.

Latest full run (2026-12-09 21:53, after the scene-search, performer,
new-package, xHamster cipher, Txxx embed2, VidZX, adultfilmindex image, iXXX
outbound, PRNvids, KVS Analdin/XGroovy, HDTube, StepRoleplay,
TNAFlix-base-class, numeric height/weight and local
Pornhub/RedTube/Eporner extractor work): **157 passed, 1 transient failure,
4 known issues, 1 skipped** across 96 package/site tests. The transient
PrivateHomeClips performer response passed on immediate retest. The known
issues are the two xRedWap egress failures and the two HQPorner Cloudflare
failures; the skip is `steproleplay` yt-dlp, disabled in
`tools/live_targets.toml` because its HLS CDN returns 404. The original
baseline before the first fix pass was 135 passed / 14 failed.

The four failures in the earlier 21:46 run (`xhamster`, `pornzog`, `xnxx`,
`xvideos`) were not site regressions: a plugin module was being rewritten while
the run executed, and one class temporarily had a non-string `_VALID_URL`.
That makes `_match_valid_url` raise `TypeError: first argument must be string
or compiled pattern` for unrelated extractors. A retest of all four after the
edits finished passed (**4 passed**), as did targeted Eporner/TNAFlix retests.

A later full run (22:01, **154 passed / 4 failed / 4 known / 1 skipped**) is not
a valid baseline either: it overlapped the getdown venv upgrade from yt-dlp
2026.12.06 to nightly 2026.12.08.232658. Three checks (`xvideos`, `xxxbunker`,
`zenporn`) failed with `yt-dlp not found at
/home/jared/getdown/.venv/bin/yt-dlp`, and `xnxx` hit an import traceback from
`yt_dlp/cookies.py` while the package was being replaced. Treat the 21:53 run
as the last comparable baseline until a suite runs after the upgrade settles.

An earlier run (21:17) overlapped the working-tree rewrite of the shared
performer fragment helpers. Its numeric `height`/`weight` failures (`bdsmx`,
`fuxxx`, `inporn`, `keporn`, `stiefmutter`, `teen21`, `uanal`, `vxxx`) came
from the scrapers installed in Stash before the 21:15 fix was deployed at
21:35. A targeted stash rerun after that deploy (**11 passed, 3 failed,
1 known**) cleared them, along with the `roccosiffredifilms`, `someporn` and
`pornone` performer failures. The remaining failures there are `myvidster`,
`qorno` and `pornmegaload`; `hqporner` stays a known Cloudflare issue.
`bigvideo` and `zenporn` yt-dlp also passed on retest.

## Official yt-dlp extractor audit (2026-12-09)

Compared the official extractors in yt-dlp 2026.12.06 with the previous
2025.04.30 release and with our local plugins. The old system-wide yt-dlp was
purged; getdown's venv (`/home/jared/getdown/.venv`) is now the only installed
copy used by the tools and live tests (2026.12.06 stable for the main audit; a
2026.12.08 nightly was installed for the re-audit below).

- **Pornhub / Thumbzilla** — official Pornhub now reads tags, categories and
  cast from `data-label` elements (the Stash YAML and script already do), adds
  origin/referer headers for media requests, rejects redirects to the homepage,
  and uses browser impersonation. The Stash script now mirrors the impersonation
  fallback for scene pages (optional `curl_cffi`) and rejects homepage redirects
  instead of parsing them.
- **xHamster** — official extractor replaced the old hex cipher handling and
  added browser impersonation. Our local base64 cipher support still takes
  precedence, while legacy ciphertext delegates to the bundled handler. Added a
  local `_fixup_formats` fallback so the plugin also works with yt-dlp releases
  that do not provide that helper.
- **Txxx** — the only official change was removal of a PornZog webpage test;
  no extractor behaviour changed.
- **SpankBang** — official extractor gained impersonation and a playlist-title
  fix. The package is disabled, so nothing was changed.
- No new official extractors match an xscrape package. The removed official
  adult extractors (`motherless`, `sharevideos`, `xanimu`, `goshgay`, `snotr`)
  are not used by this collection. `redtube`, `eporner`, `tnaflix`, `manyvids`,
  `beeg`, `drtuber`, `nuvid`, `pornflip`, `myvidster` and `zenporn` are
  unchanged.
- The generic TLS-fingerprint detection and format-header changes in
  `common.py` affect download diagnostics, not the Stash metadata scrapers.

### Nightly re-audit (2026-12-09, 2026.12.6 → 2026.12.8.232658.dev0)

Stable 2026.12.06 was already the newest stable release, so the re-audit used
the 2026.12.08 nightly that is now installed in the getdown venv. The delta was
generated with `.opencode/skills/ytdlp-upgrade/scripts/extractor_diff.py`
compared against every xscrape package and local plugin.

- **New extractors (1):** `spwn` (`spwn.jp` / `crew.spwn.jp`), a Japanese
  streaming platform. Not an adult site in this collection and no xscrape
  package matches it.
- **Modified extractors (5):** `canalalpha` (rewritten metadata parsing),
  `nrl` (rewritten NRL.com Watch extractor, AU geo), `patreon` (duration and
  description handling), and the YouTube clients in `youtube/_base.py` /
  `youtube/_video.py` (forced STS v8 player variants and player-config
  handling). No adult extractor changed and none were removed.
- **Core changes:** `YoutubeDL.py` split its format-field/numeric-field tables,
  `utils.update_url()` gained a `safe` keyword (backwards compatible),
  `utils/_jsruntime.py` changed an import, and `extractor/common.py` only
  reworded the RTMP format documentation. None change behaviour used by the
  local plugins.
- **xscrape impact: none.** No changed extractor is referenced by an xscrape
  package by domain, class name, official-module import, or same-named local
  plugin. The Stash scrapers are independent of yt-dlp, so there is nothing to
  port or re-vendor. No adult site in the collection changed.
- **getdown state:** the venv was force-reloaded after the install, so the 12
  active/queued downloads were interrupted and requeued. The 22:01 live run
  overlapped the package replacement and is not a valid baseline (see the
  header). No live yt-dlp retest was run as part of this audit; the nightly is
  a development build, so roll back with `upgrade_ytdlp.py --version
  2026.12.06` if a stable install is preferred.

## Pornhub scene metadata recovery (2026-12-09)

- **Root cause of the missing Pornhub performers/tags:** the scripted
  `sceneByQueryFragment` action only searched Pornhub and returned the first
  search card. Search cards contain title, URL, image and studio but no
  performers/tags, so every orchestrator scrape that used a title instead of a
  URL produced `performers=0 tags=0`.
- The script now follows the matched card to the real scene page and parses
  title, code, date, duration, image, studio, performers and tags. It also
  rejects homepage redirects (Pornhub uses a 200 homepage redirect for blocked
  or removed videos) and retries with `curl_cffi` Chrome impersonation when a
  plain request is redirected. `sceneByURL` now also accepts legacy
  `/video/show?viewkey=` links.
- Before the fix, all 14 Pornhub apply results from 2026-12-05 to 2026-12-07
  had no performers/tags. After the fix, the next four results returned between
  2-4 performers and 19-26 tags. A fresh title scrape of
  `BiEmpire Bisexual Ass Fucking Orgy Train` returns 3 performers and 23 tags.
- `details` stays null on the sampled free scenes by design: the page has no
  uploader description block, only the generated `og:description` ("Watch … on
  Pornhub.com, the best hardcore porn site …"). The scraper omits that
  boilerplate instead of importing it as scene details.
- **Pending Stash cleanup:** these scenes were scraped before the fix and still
  have missing performers/tags (some have partial data from other scrapers):

  `604, 1897, 587, 4621, 4483, 4595, 3257, 4947, 2101, 4311, 2757, 4837,
  4338, 4365`

  Four more were previewed before the fix but applied after it, so their apply
  field list omitted performers/tags even though the re-scrape returned them:

  `2460, 2529, 2517, 2789`

  Re-scrape and apply the performer/tag fields to these scenes to restore the
  metadata.
- **Orchestrator follow-up:** queued apply jobs capture the field selection from
  the preview. If a scraper is updated while a job is queued, the preview can be
  stale and the apply re-scrape returns fields the reviewer never selected.
  Consider revalidating performer/tag availability at apply time, or warning
  when the apply result contains unselected fields.

## Resolved during setup

- **SexyHub, IAFD and ManyVids** were false failures. The harness was invoking
  Stash's fragment path (`scrapeSingleScene`) instead of the URL router. URL
  tests now use `scrapeSceneURL` / `scrapePerformerURL`, which exercises
  `sceneByURL` / `performerByURL`. All three pass.
- **EastBoys** was shadowed by a community scraper. The duplicate community
  directories were moved outside the scrapers tree, and the daily summary now
  flags duplicate YAML stems.
- **KVS SexVid and Xozilla** fallback URLs were stale or listing pages. Fresh
  real scene URLs are in `tools/live_targets.toml`; both pass.
- **AlohaTube** now works after adding `txxx.me` to the TXXX extractor. The
  redirect target is proxy-blocked, so the live test uses the direct path.
- **Qorno** now works via a new `around.xxx` extractor that reads the partner
  page's KVS media URLs.
- **PornDoe** was a proxy-egress failure, not a plugin failure. The plugin works
  direct; the live test now uses the direct path and documents the proxy block.
- **TubeBDSM** was using a truncated outgoing token. The full real token is now
  the test target; both Stash and yt-dlp pass.
- **xHamster** yt-dlp was misdiagnosed as an age gate. xHamster had replaced its
  hex source ciphertext with a base64 variant; the plugin now decrypts both and
  refreshes the key table from `xplayer.js` if it rotates. The live target
  passes.
- **xHamster in getdown** kept failing after that fix because the daemon had
  imported the previous plugin module at startup. Fresh yt-dlp processes (the
  live tests) passed while the daemon did not. `install-scrapers.sh` now
  restarts `getdown` when plugin files are newer than the running process, and
  the extractor distinguishes a blocked/age-gated page from an undecipherable
  player.
- **Beeg** rejected some library URLs with HTTP 400. The site canonicalises
  ids with a leading zero (`beeg.com/-0275526492479294`), but the Externulls API
  parses them as integers and rejects the leading zero. The extractor now strips
  it for API calls while keeping the URL id for naming.
- **TPorn → Manysex** embeds were unsupported. New `ManysexIE` in the `tporn`
  package reads the `/api/json/video/...` metadata and `/api/videofile.php`
  media paths, decodes the site's base164-obfuscated URLs, and offers HLS with
  an MP4 fallback. Both direct Manysex URLs and the TPorn delegation work.
- **iXXX** cleared its server-side age gate for the shared egress on
  2026-12-08, but the old direct `/video/323224/...` target now returns 404.
  The daily target is now a real `/out/?l=...` card link; the outbound payload
  points at `fhgte.com`, which redirects to `fhchannel.com`. The FapHouse
  yt-dlp extractor now accepts `fhgte.com` as a third alias, so the iXXX
  outbound handoff resolves formats instead of falling through to the generic
  extractor's 400. Both Stash and yt-dlp iXXX tests pass.
- **PRNvids** yt-dlp failed because the previous target's xHamster embed now
  returns HTTP 410 and the underlying video is 423 Locked. The target was
  refreshed to a scene whose PornHub embed still resolves; the extractor's
  external-player handoff was already correct. Both halves pass.
- **KVS** now covers `analdin.xxx`, `xgroovy.com` and `hdtube.porn`. Analdin
  exposes the usual flashvars (models, categories, tags) and a `hp-duration`
  block; XGroovy has no flashvars, so `XGroovyIE` reads the `VideoObject`
  JSON-LD and the direct `<source>` tags. HDTube uses slug scene URLs with
  flashvars carrying only the numeric id, video files and categories, so the
  cast, categories and channel are read from the page's description badges.
  All three have scene URL/name/fragment and performer URL/name/fragment
  actions. Performer name search falls back to a direct `/models/<slug>/` or
  `/pornstars/<slug>/` check because the indexes are paginated.
- **Steproleplay** is a new package. Scene pages expose `VideoObject` JSON-LD
  (title, cover, duration, date, tags, model) and model pages are
  `/models/89glwc/<slug>/` tag pages. There is no `sceneByName` because the
  site search is client-side lunr. The JSON-LD HLS manifest (and the ad-SDK
  player behind it) returned HTTP 404 for every sampled scene, so the yt-dlp
  half is skipped in the live target until the CDN works; metadata scraping
  passes.
- **Beeg leading-zero URLs, Tporn-to-Manysex embeds and HDTube flashvars**
  were failing only in the long-running getdown daemon. The synced plugins
  handled them correctly; reloading getdown made the fixes take effect. The
  installer now reloads plugins through the getdown API, so future syncs do
  not need a manual service restart.
- **xHamster creator pages** (`/creators/<slug>`) are now accepted by
  `performerByURL`, not just `/pornstars/<slug>`. The page uses the same
  performer markup, so `Marie Hardon` now scrapes with bio fields and avatar.
  The live harness also stopped treating `performerByFragment` as a
  `performerByName` action; it was asking Stash to load a performer by name
  from a scraper that only implements the fragment path, which produced
  intermittent `scraper operation not supported` failures.
- **TNAFlix base class was registered as a real extractor.** Its
  `TNAFlixNetworkBaseIE` had `_VALID_URL = None`, so iterating extractors for
  URLs without an earlier match raised `TypeError: first argument must be
  string or compiled pattern`. This broke xHamster, PornZog, XNXX and XVideos
  yt-dlp tests intermittently. The base class is now `_TNAFlixNetworkBaseIE`
  and is skipped by the plugin loader.
- **Beeg leading-zero ids** were already stripped for API calls in yt-dlp, but
  not in the Stash scraper or the thumbnail URL. `beeg_scraper.py` now strips
  the zero for `store.externulls.com/facts/file/...` and returns the canonical
  thumbnail, and `BeegIE` builds the thumbnail from the stripped id. Performers
  are deduplicated case-insensitively (some facts list the same person twice).
- **Manysex media returned HTTP 403**: the extractor used the
  `videomanysex.com` embed URL as the `Referer`, which the CDN rejects.
  `ManysexIE` now sends `https://manysex.tube/`, so HLS extraction and media
  downloads work again. Verified with a 2-second ranged download.
- **Stale performer URLs** on PornOne and Some.Porn now fall back to an exact
  name search when the stored URL returns 404. PornFlip also drops its
  `default-user.png` placeholder instead of returning a dead image URL.

## Added capabilities

- **RedTube** is now covered by the daily Stash suite and its scene output
  includes the numeric code from the URL. A local `RedTubeIE` plugin under
  `redtube/yt_dlp_plugins/extractor/` vendors the official 2026.12.06
  extractor, so downloads do not depend on the built-in copy surviving.
- **Pornhub** now ships a scene-focused local `PornHubIE` under
  `pornhub/yt_dlp_plugins/extractor/`. It covers `view_video.php?viewkey=`,
  `/video/show?viewkey=`, `/embed/<id>`, `/shorties/<id>`, the `.com/.net/.org`
  hosts and `pornhubpremium.com`, with `Origin`/`Referer` media headers and the
  flashvars/mediaDefinitions and get_media paths. Playlist/user/channel IEs and
  the PhantomJS challenge wrapper are intentionally left to the official
  extractor.
- **Eporner and TNAFlix** also gained local plugins (`EpornerIE`, `TNAFlixIE`)
  adapted from the official 2026.12.06 extractors. Both pass the live harness.
  TNAFlix needed a real fix, not just a copy: the official extractor only reads
  the legacy signed `.fid` XML config, but the site now embeds signed MP4s
  directly in the scene page (the official extractor fails live). The local
  plugin parses `<video><source>` qualities first and keeps the XML path as a
  fallback. `player.tnaflix.com/video/<id>` is folded into `TNAFlixIE`.
  Empflix/MovieFap classes are dropped as out of scope.
- **iPornTV** now has a Stash script scraper to match the existing yt-dlp
  extractor. It returns title, code, date, duration, thumbnail, description,
  keywords, performers (with profile URLs/images) and a fixed `iPornTV`
  studio; `sceneByName`, `performerByURL` and `performerByName` are supported.
  The package stays outside the published release set but is installed locally
  and covered by the daily suite.
- **Faplane** is a new YAML-only package for `faplane.com`, using the same
  Next.js/JSON-LD platform as VidZX. It covers scene URL, name search and
  query-fragment results. Scene pages do not link their models, so performer
  support is deferred.
- **VidZX** is a new YAML + yt-dlp package for `vidzx.org`. It scrapes scene
  URL, name search and query-fragment results from JSON-LD and direct MP4
  sources. Performer pages exist but scene pages do not link their models, so
  performer support is deferred.
- **Txxx** now accepts `/embed2/<id>` player URLs in addition to `/video(s)/`
  and `/embed/`, including query strings such as `?promo=...`.
- **GayHDPorno** is a new YAML-only package with scene URL, name search and
  query-fragment actions. It has no performer catalogue.
- **Beeg** now has `sceneByName`. It uses the WebSocket tag/people search,
  then reads the matching tag's videos. Long titles fall back to keyword
  windows, so results are tag-based candidates rather than exact title matches.
  The script installs the `websockets` dependency into the xscrape venv on
  first use.
- **Kink** `sceneByName` now uses the scripted search path with shorter
  keyword-window fallbacks, instead of the XPath search that returned nothing
  for long titles.
- **IAFD** now has `sceneByName`, `performerByName`, `sceneByFragment` and
  `sceneByQueryFragment`.
- **HotGuysFuck** now has `performerByURL`, `performerByName` and
  `performerByFragment`, using its Next.js model pages and model search API.
- **BiGuysFuck and SugarDaddyPorn** now share
  `_xscrape_shared/hgf_network_scraper.py` for performer URL/name/fragment
  support on the same platform.
- **BigVideo** now has `performerByURL` and `performerByFragment` for
  `/star/<slug>/` profile pages.
- **Beeg** now has performer name/URL/fragment support through its people tags
  (`/tag/<slug>` and the tag API).
- **PrivateHomeClips** now has performer URL/name/fragment support through the
  KVS model API.
- **Txxx** now has performer URL/name/fragment support through the KVS model
  API, including bio, birthdate, country, height, weight, measurements,
  aliases, tattoos and career dates.
- **PRNvids** now has performer URL/name/fragment support through its
  `/actor/<slug>/` pages and WordPress `actors` REST taxonomy.
- **Porntry** now has `performerByURL`, `performerByName` and
  `performerByFragment`, and scene metadata now includes model URLs.
- **Eporner** now has `performerByURL`, `performerByName` and
  `performerByFragment`, including profile bio, country, height, weight and
  measurements.
- **Thumbzilla** now has `performerByURL`, `performerByName` and
  `performerByFragment`, including birthdate, height, weight, measurements,
  aliases and bio.
- The daily harness now rotates URL and search actions, so `sceneByName` and
  `performerByName` are exercised instead of only URL scraping.

## Data-quality fixes

### Numeric performer height/weight rejected by Stash

Stash script scrapers must return `height` and `weight` as strings. Several
KVS-style scrapers (`01tube`, `bdsmx`, `vxxx`, `uanal`, `teen21`, `inporn`,
`keporn`, `fuxxx`, `xcavy`, `pornmegaload` and `stiefmutter`) returned Python
integers, so Stash logged `cannot unmarshal number into Go struct field
ScrapedPerformer.height/weight of type string` and discarded the whole
performer fragment. All now return strings.

### Rocco Siffredi Films stdin crash on trailing backslash

Stash can send a performer URL ending in a literal backslash
(`.../actor/Kelly-Stafford\`), which produced an unterminated JSON string and
the script died with `JSONDecodeError` / `EOF`. The scraper now falls back to a
targeted `url` extraction when strict JSON parsing fails and strips a trailing
backslash from the URL.

### KVS `tags` returned as an object (Txxx and PrivateHomeClips)

Getdown's Stash finalization logged fake tags such as
`'199760': {'title': 'Slim'`, which were then filtered as name-derived tags or
created as real Stash tags. The KVS JSON API now returns `video["tags"]` as a
mapping keyed by tag id:

```json
{"199760": {"title": "Slim"}, "191032": {"title": "Romantic"}}
```

Both `txxx/txxx_scraper.py` and
`privatehomeclips/privatehomeclips_scraper.py` did
`str(video.get("tags") or "").split(",")`. Stringifying the mapping shredded
its Python repr into fake tag names. Both scrapers now use a shape-aware
`_name_list()` helper that reads dict values, lists of objects/strings, or a
comma-separated string, and deduplicates cleaned names. Regression tests cover
the dict payload and the other supported shapes.

### Pornhub tags duplicated by case (open)

`sceneByURL` uses `pornhub.yml`, which returns both category and tag labels:
for `ph59fc6d2be90ab` the live scrape produced `Amateur`/`amateur`,
`Anal`/`anal`, `Big Ass`/`big ass`, `Big Dick`/`big dick`, `Cumshot`/`cumshot`
as separate tags. The scripted `parse_scene_page` deduplicates
case-insensitively; the XPath path cannot. Stash may collapse these when it
merges names, but if duplicates reach the database, route `sceneByURL` through
the script's tag list or add name normalisation at the merge step.

Priority: low (data quality).

Stash data cleanup is pending and must be handled separately; this change did
not delete or edit any Stash data:

- tag id `11895`, name `'199760': {'title': 'Slim'` — attached to scene `7490`
- tag id `11896`, name `'191032': {'title': 'Romantic'` — attached to scene
  `7491`

## Live failures to fix

The remaining items below are tracked as `known_issue_stash` /
`known_issue_ytdlp` in `tools/live_targets.toml`, so the daily job reports them
separately from unexpected regressions.

### ~~xHamster — yt-dlp sees an age-verification page~~ (resolved)

xHamster moved its player sources to a base64 ciphertext that the repo plugin
now deciphers. The remaining failures came from a stale copy of the plugin in
the getdown tree, not from the site itself. After running
`python3 tools/install_ytdlp_plugins.py`, both the xHamster target and
BigVideo's delegated XHamster target resolve formats.

The harness and getdown now use the same updated plugin. The installer skips
`__pycache__`, `*.pyc`, `*.pyo` and `*.swp`, so it no longer trips over
root-owned bytecode caches left by earlier root-run syncs.

Priority: none.

### ~~PornSlash — player no longer exposes an HLS master~~ (recovered)

The video page and embed page briefly shipped a JS player that loaded a
placeholder `https://test.com` source and asked `/media/report` for the real
manifest, which returned `{"status": false, "msg": ""}`. The site recovered
without a plugin change: the same target now returns five HLS formats on
repeated runs. The known-issue entry was removed so a future regression is
reported normally.

Priority: none.

### ~~iXXX — Cloudflare 403 for Stash and yt-dlp~~ (resolved)

The gate was inactive for the shared egress on 2026-12-08 and the direct
`/video/` target had 404ed. The live target is now an `/out/` card link, and
the FapHouse extractor accepts the `fhgte.com` redirect host used by those
links. See the resolved list above.

Priority: none.

### xRedWap — proxy tunnel / HTTP 503

The configured HTTP proxy returns `CONNECT 503` for `xredwap.com`, and a direct
connection times out from this host. The Stash script can also surface
`curl: (22) The requested URL returned error: 503` when the proxy passes the
error through as an HTTP response; that is the same egress failure, not a
scraper parse bug. The SOCKS5 proxy on the same host also times out. There is
no other egress available here, so this stays a documented environment
limitation until a working route exists.

Priority: medium (environment-dependent).

### xvideos.red — RED membership required

`xvideos.red` is the premium RED mirror, not a free xvideos.com mirror. Its page
marks sampled videos as `is_premium` / `is_ppv`, and the player endpoint
returns `{"result": false, "code": 403, "message": "You need to be a RED
member to access this feature"}` even though the equivalent xvideos.com URL
exists. No extractor was added: a free download cannot be produced without RED
membership cookies, and the URL should keep reporting as unsupported unless a
member-cookie path is added later.

Priority: low (content is paid).

### HQPorner — Cloudflare challenge returns 403

Both the Stash scraper and the yt-dlp extractor now receive a Cloudflare
`Just a moment...` page with HTTP 403. Browser headers do not help,
`curl_cffi` impersonation still gets the challenge, and FlareSolverr times out
after 60 seconds. This is an anti-bot/egress block rather than a parser change.
Tracked as a known issue until a working cookie or egress is available.

Priority: medium (environment-dependent).

### ~~PRNvids — delegated media host returns 410 Gone~~ (resolved)

The old target's xHamster embed is now 410/423 (removed video). The target was
refreshed to a scene whose PornHub embed resolves; no extractor change was
needed. See the resolved list above.

Priority: none.

### ~~adultfilmindex — performer image CDN returns HTTP 418~~ (resolved)

Stash logged `Could not set image using URL https://cdn.adultfilmindex.com/...:
http error 418`. The CDN returns 418 to Go's default image-fetch UA but 200 to
`stashjson`/`Stash` user agents. Stash accepts a base64 `data:` URI directly
from a scraper, so `adultfilmindex_scraper.py` now fetches the image through the
same `stashjson` client and returns it embedded. The metadata and image both
scrape cleanly, with a fallback to the original URL if the image request fails.

Priority: none.

### Qorno — library performer URL points at a placeholder

`performerByURL` returns nothing for `https://www.qorno.com/pornstar/x`. That
target is selected from the Stash library, not `tools/live_targets.toml`, so the
likely cause is a bogus imported performer URL whose slug is the literal `x`
rather than a real model. In the full 21:53 run the same package passed via
`performerByName` for "Brandi Love" (canonical URL
`/pornstar/brandi-love`), so the scraper itself is fine. Confirm against the
Stash performer record and either fix or delete the URL. The scraper should
also treat a 404/empty performer page as "no result" rather than a hard error.

Priority: low (library data).

### MyVidster — long library titles defeat `sceneByName`

The 21:35 run fed a full library scene title (a RedTube video title with
punctuation) and returned no search result; the 21:53 full run passed with the
short query "Well oiled hole". So the search endpoint works but is sensitive to
long, noisy titles. Add the same kind of query cleanup the Pornhub script uses
(strip site suffixes, resolutions, IDs and punctuation; retry with keyword
windows) before declaring no result. If short queries still fail for some
titles, drop `sceneByName` instead of reporting it as a package failure.

Priority: medium (reproducible search-quality gap).

### PornMegaload — `performerByName` returns nothing for "Ace Bigs"

The 21:35 targeted run returned nothing for `Ace Bigs`, but the 21:53 full run
passed `performerByName` for "Abby North"
(`/porn-models/Abby-North/7850/`). The search path works; "Ace Bigs" may simply
not exist on the site or may need a different spelling. Verify whether the
performer has a page, then either refresh the target or document a curated
performer URL in `tools/live_targets.toml`.

Priority: low (target-specific).

### PornOne — invalid library target times out

The 21:32 run tested `https://pornone.com/lilly-james-porn-videos-99999/` and hit
the 90 s Stash timeout. The `-99999` id is a placeholder, not a real scene, and
the harness picked it from the Stash library rather than
`tools/live_targets.toml` (which holds the real Abella Danger performer URL).
Clean or override the bogus library URL. Also consider a shorter per-target
timeout for 404/empty pages so a bad URL fails fast instead of consuming the
queue deadline.

Priority: medium (library/test-data).

### ~~Pornhub — performer, studio and tag actions return null~~ (resolved)

A manual live scrape returned title, code, date, URL and image, but `details`,
`studio`, `performers` and `tags` were all null. The cause was the scripted
`sceneByQueryFragment` path returning only a Pornhub search card (no
performers/tags), plus blocked/removed scenes being served as a homepage
redirect. The script now fetches and parses the scene page, rejects homepage
redirects, retries with browser impersonation, and accepts legacy
`/video/show?viewkey=` URLs. A fresh title scrape returns 3 performers and
23 tags. `pornhub.yml` and the script remain the Stash path; downloads now use
the local scene-focused `PornHubIE` under `yt_dlp_plugins/` (see Added
capabilities), which mirrors the official 2026.12.06 extractor. Pending stale
scenes are listed in the Pornhub recovery section above.

Priority: none (resolved; data cleanup remains).

## Capability gaps

### getdown reload endpoint leaves stale status listeners

`POST /api/reload-plugins` re-execs the daemon in place, which is the right
behaviour for yt-dlp's process-global plugin registry. However, `os.execv` keeps
open file descriptors, so the status server's listening socket survives each
reload. Subsequent reloads bind a new listener while the old one stays bound but
has no accepting thread, so after a few reloads `/api/status` intermittently
times out (curl 000) even though `/api/reload-plugins` still answers.

Fix in getdown: mark the HTTP server socket non-inheritable
(`socket.set_inheritable(False)`) or close it before `os.execv`. Until then,
`sudo systemctl restart getdown` clears the stale listeners.
`install-scrapers.sh` therefore reloads only when plugin files actually changed
and does not depend on `/api/status`.

### Missing site scrapers

#### Loyalfans — no scraper for the Angular SPA

Target: `https://www.loyalfans.com/<slug>/video/<post-slug>`. There is
currently no Loyalfans Stash scraper. The page is an Angular SPA: static HTML
only exposes generic site metadata (title `LoyalFans.com`, generic OG tags), so
an XPath-only `sceneByURL` scraper cannot read the scene.

Public JSON endpoints answered without authentication from this host:

- `GET https://www.loyalfans.com/api/v2/profile/star/{slug}/` — profile JSON
  (`data.user`, counters, profile photo, etc.).
- `GET https://www.loyalfans.com/api/v2/social/timeline/{slug}?limit=4&page=0`
  — `timeline` posts. A post can include `video_object.video_url` or
  `video_object.video_trailer`, photos, `created_at`, slug/uid, reactions, etc.

Desired scope: `sceneByURL` (map the video URL to the media/model slug and match
the post in the public timeline), `sceneByName`/`sceneByFragment` (title search
over public timeline/profile posts), and `performerByURL`/`performerByName`
when the profile JSON exposes the model. Capture title, date, details,
thumbnail, tags, and studio/model where present.

Third-party implementations (Vergil9000/LoyalFans, UltimaScraperAPI) use a
Bearer token for authenticated timelines and note that paid/DRM-protected media
may not be downloadable. Target public and preview content only.

Priority: medium (Angular SPA; the public API may change; auth/DRM limits mean
paid content may be unavailable).

### Missing yt-dlp extractors

These published packages currently have no local yt-dlp extractor:

`BiGuysFuck`, `SexyHub`, `SugarDaddyPorn`, `adultfilmindex`, `hotguysfuck`,
`iafd`, `kink`, `manyvids`, `porntry`, `yousex`.

Not every package needs one, but the next high-value download targets are the
Pornhub-network sites that only have Stash scrapers (`SexyHub`, `BiGuysFuck`,
`SugarDaddyPorn`, `HotGuysFuck`) and `manyvids`.

### Missing performer support

These scene scrapers still have no `performerByURL`:

`alohatube`, `aznude`, `faplane`, `myvidster`, `teentuber`, `thefantazy`,
`vidzx`, `vip4k`, `wapbold`, `xfeed`, `xredwap`, `xxxbunker`, `yousex`.

The API/site audit found no performer route or model API for `teentuber`,
`thefantazy` or `xfeed`; they appear to have no performer catalogue. The rest
are aggregators (`alohatube`, `aznude`, `myvidster`, `wapbold`, `xredwap`,
`xxxbunker`, `yousex`) or explicitly have no performer pages (`vip4k`).
`faplane` and `vidzx` have `/model/<slug>` pages and a model index, but scene
pages do not link their models, so a profile parser alone cannot attach
performers to scenes. `privatehomeclips`, `prnvids` and `txxx` were found to
have performer pages after all and are now implemented.

### Missing scene-name search

`steproleplay` has no `sceneByName`: the site's `/search/?q=` page is empty and
the real search runs against a client-side lunr index. Adding name search would
require parsing that index or reproducing its query. Scene URL and performer
actions work.

### Group/gallery coverage

Only `adultfilmindex` and `iafd` declare group actions, and Stash's group
scrape path is not currently exercised by the daily suite. `SexyHub` declares
gallery actions. These are lower priority than scene/performer coverage but
should be added once the group API path is confirmed.

### ~~Deprecated `url` key in script output~~ (resolved)

Stash v0.32 logs `reading script result: json: unknown field "url"` for the
deprecated singular key, then retries leniently. All xscrape script scrapers
now pass their final Stash response through `_stash_result()`, which recursively
renames `url` to `urls` (top-level scenes, nested performers and studios) before
writing JSON. Tag entries are kept URL-free because `ScrapedTag` has no `urls`
field; a tag URL produced `unknown field "urls"` after the first migration.
`tools/tests/test_stash_output_schema.py` guards that every script keeps the
normaliser and checks the recursive behaviour.

Community scrapers installed outside this repository may still emit `url`;
those are not covered by the collection test.

## Non-scraper log findings (2026-12-09 scan)

These come from Stash/getdown logs but are not xscrape parser failures. They
are recorded here so they are not lost.

- **Transcode failures** on
  `/data/media/Adult/2020/Keep/5463772_RoccoSiffredi Anal Orgy with Horny Euro Teens_720p.flv`:
  ffmpeg reports `[flv] Packet mismatch 134479872 2052 2052` for every seek.
  The file is likely truncated/corrupt; remux or replace it to restore previews.
- **YouPorn** (community scraper) passes the literal string `{url}` to Stash:
  `failed to load URL "{url}": unsupported protocol scheme ""`. Fix its YAML or
  script argument substitution.
- **`Int field Duration is string in mappedResult`** appears when one scraper
  in the Scrape Orchestrator chain returns a string duration. Cast it to int
  in that scraper.
- **`availablePackages ... Get "xscrape": unsupported protocol scheme ""`**
  means a package source is configured as a URL with the bare value `xscrape`.
  Set it as a local source path, not a remote URL.
- **Community scraper batch errors** (BangBros, Brazzers, Czech Hunter,
  AdultEmpire, AdultPrime, BBWHighway, BoundHeat, AnalVids) are API/search
  failures in community packages, not xscrape. They cluster around bulk scans
  and look like rate limits/auth or changed APIs. The 2026-12-09 window adds a
  precise signature for BangBros/Brazzers/Czech Hunter:
  `{"code": 1000, "message": "Input validation errors.", "errors": [{"code":
  1752, "message": "CASM", "field": "search"}]}` followed by
  `Failed to search '<site>'`. The sites now reject the community scrapers'
  search payload; those packages need an upstream fix.
- **JellyfinSync** logged `name '_cover_import_error' is not defined` once. It
  did not recur after the Stash restart; reload the plugin if it returns.
- **Performers Toolkit** emits a `datetime.utcnow()` deprecation warning on
  every call (295 times in the last day). Plugin hygiene, not a scrape failure.
- **ThePornDB** returned HTTP 422 thirteen times during a bulk scan. It is a
  remote provider/plugin issue; no xscrape scraper is involved.
- **Scrape Orchestrator** still includes non-fragment scrapers
  (`AnalVids`, `FileMetadata`, `builtin_autotag`) in its fallback list, which
  produces `scraper operation not supported` errors. Exclude those from the
  fragment/fallback tiers.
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
- **getdown → Stash authentication outage (resolved):** from 11:28 to 20:58
  getdown logged 401 Unauthorized against `http://10.10.10.6:9999/graphql`
  (3,124 occurrences) and then `Could not check Stash job queue: Authentication
  error` (781), backing off with `Stash busy with unknown number of task(s)`.
  A getdown restart/credential refresh at ~20:59 restored normal `STASH START`
  / `STASH SCENE` calls. If it recurs, check getdown's Stash API key and Stash's
  API key settings before blaming scraper code.
- **getdown reload deferred during active downloads:** the reload endpoint
  returned `409` with `RESTART BLOCKED: N download(s) are still running` and
  `PLUGIN RELOAD deferred`. This is expected; `install-scrapers.sh` retries and
  then falls back to a systemd restart. Do not treat the 409 alone as a failed
  deployment.
- **RedTube empty downloads:** 13 RedTube downloads failed with
  `ERROR: The downloaded file is empty`, while other RedTube URLs succeeded in
  the same period. This looks per-video/CDN rather than an extractor-wide
  failure; retry the URL and check the selected format before changing the
  scraper.
- **Pornhub performer-search token fetch:** one warning,
  `Failed to retrieve token for performer search`, at 21:35. The homepage token
  request was likely redirected/blocked; scene-page fetches now have an
  impersonation fallback, but `get_token()` does not. If it recurs, apply the
  same `curl_cffi` fallback to the token/search path.
- **Beeg cover cache 404:** Stash logged
  `Could not cache thumbnail for https://beeg.com/-0562581717318952:`. The
  trailing colon is not part of the scraper's `thumbs.externulls.com` image URL,
  so this is cover/URL cleanup rather than a Beeg metadata failure.
- **Unattributed script EOF / signal killed:** `could not unmarshal json from
  script output: EOF` recurs at 21:49:45, 21:50:10, 21:54:30, 21:54:45,
  21:56:32 and 21:57:14, and one 21:54:45 entry is preceded by
  `Plugin returned error: signal: killed`. None carry a scraper name, and the
  window overlapped several concurrent live runs plus a queue backlog. This is
  no longer a one-off deploy artifact. Improve the collector so it associates
  the kill/EOF with the preceding `loadURL`/scrape context, then retest while
  the queue is idle; if it persists without live-test load, treat it as a
  plugin sandbox/timeouts issue.
- **getdown config deprecation:** `[stash].tag_name is deprecated and will be
  removed; use [stash].tags instead.` Update the getdown config before the next
  getdown release removes the key.
- **Stash queue backlog** produces long `Stash busy ... backing off` stretches
  during bulk scans. This is throughput, not an error.

## Test-data maintenance

- Refresh targets as sites change; iXXX and PRNvids were refreshed on
  2026-12-08 after their previous targets 404ed or lost their embed.
- `kvs/analdin`, `kvs/xgroovy` and `kvs/hdtube` use full scene URLs with their
  slugs; the short `.../videos/<id>/` forms return 403/404 on those sites.
- `steproleplay` has `skip_ytdlp = true` until its HLS CDN stops returning 404.
- `12milf` is tracked as a known issue for HTTP 429 rate limits during repeated
  test runs; both Stash and yt-dlp paths are affected when the site is
  throttling. The normal daily cadence should pass.
- `inporn` hit a transient proxy CONNECT 503 during a repeated run. The yt-dlp
  retry now backs off twice before reporting a failure.
- `bigvideo` yt-dlp delegates to the source host; after the xHamster ciphertext
  update it resolves formats again.
- Keep `tools/live_targets.toml` overrides to real content URLs, not listing
  pages.
- Re-run `python3 tools/live_plugin_tests.py --dry-run` after changing URL
  patterns or targets.
- **Do not run the live suite while plugin modules are mid-write.** A partially
  saved `yt_dlp_plugins` file can change extractor registration for the whole
  collection and produce unrelated failures (see the 21:46 run). Finish the
  edit, run the offline suite, then start the live run.
- **Do not run the live suite during a yt-dlp upgrade.** Replacing the binary or
  site-packages in the getdown venv mid-run produces `yt-dlp not found` and
  import tracebacks that look like extractor failures (see the 22:01 run).
  Wait for `pip`/the upgrade script to finish, run
  `/home/jared/getdown/.venv/bin/yt-dlp --version`, reload the getdown plugins,
  and only then start the suite.
- **Deploy before triaging a run.** The harness drives the scrapers installed
  under `/data/stash/config/scrapers/xscrape/`, not the working tree. The
  2026-12-09 21:17 run reported eight `height`/`weight` failures whose fix was
  still only on disk; after `./install-scrapers.sh` at 21:35 they all passed.
  Run the deploy first, then treat a failure as a real regression.
- `pornone`'s failing target came from the Stash library, not
  `live_targets.toml`: the `...-porn-videos-99999/` id is fabricated and hangs
  until the Stash timeout. The curated Abella Danger performer URL is correct;
  clean the bogus library record.
- `qorno`'s failing target comes from the Stash library performer record
  (`/pornstar/x`), not from `live_targets.toml`; clean the library URL or add a
  curated override. `myvidster` and `pornmegaload` failures are also
  library-derived search inputs, not curated targets.

## Repository and tooling findings (2026-12-09)

- **Manifest version drift.** `pornone`, `pornhub` and `someporn` all had
  `version:` values that no longer matched the SHA-256 of their manifest
  `files`, and the builder used to abort on the first one. `build_release.py
  --check` now validates every manifest and reports all mismatches together,
  and the Test workflow runs it. There is still no automatic bump tool, so a
  packaged file change needs a manual version re-hash.
- **`docs/SUPPORTED-FEATURES.md` drifted silently.** The last committed matrix
  said 79 enabled / 62 yt-dlp / 76 Stash; the tree was at 82 / 64 / 81, and is
  now 82 / 68 / 81 after the four new extractors. The generator has `--check`,
  and the Test workflow fails when the file is stale; regenerate with
  `python3 tools/build_feature_matrix.py`.
- **`iporntv` is release-excluded but still in the tree.** It is not built or
  deployed (see `tools/packages.toml`) and it never routes its result through
  `_stash_result()`, so it fails the Stash output contract. The contract test
  now skips it, but the package should either be deleted or brought back under
  the shipped-scraper rules; a half-maintained package in the tree invites
  accidental deployment.
- **The dev host has no `python`/`pytest` on PATH.** `python3` is 3.13 but the
  test dependencies from `AGENTS.md` are not installed system-wide, so
  `python3 -m pytest` fails with `No module named pytest`. Until a venv is
  standardised, run the suite as
  `uv run --no-project --with pytest --with PyYAML --with requests --with lxml --with curl_cffi --with fastbencode --with yt-dlp python -m pytest -q`,
  or add a documented `tools/test.sh`.
- **The new-package burst needs a versioning pass.** Several manifests were
  re-hashed in this session; run the bump/check tool over all packages before
  the next release build to avoid another partial failure.
- **Vendored extractors now drift from official yt-dlp.** Pornhub, RedTube,
  Eporner and TNAFlix join Nuvid, Thumbzilla and others as local copies of
  official extractors. The copies are the point (official adult extractors get
  removed), but a site-side fix in yt-dlp will not reach them automatically.
  Re-check the upstream files when a live extraction regresses and record the
  upstream commit/date in the package README.
- **No plugin-registry guard.** A single public `*IE` class with a missing or
  non-string `_VALID_URL` breaks URL matching for unrelated extractors (the
  TNAFlix base-class incident). Add a test that imports every
  `*/yt_dlp_plugins/extractor/*.py` module and asserts each registered class
  has a string/regex `_VALID_URL`, plus an `yt-dlp --simulate` smoke run over
  one URL per package, so the next bad plugin fails in CI instead of during a
  bulk scan.

## Suggested order of work

1. Re-scrape and apply performers/tags to the stale Pornhub scenes listed in
   the 2026-12-09 recovery section.
2. Add the plugin-registry guard test and a per-package `yt-dlp --simulate`
   smoke run.
3. Fix MyVidster long-title search cleanup (or drop `sceneByName`).
4. Attribute `signal: killed` / EOF entries to a scraper in the collector.
5. Run `./install-scrapers.sh` before triaging a live run and keep the daily
   target set fresh.
6. If Pornhub performer search starts failing repeatedly, extend the
   `curl_cffi` fallback to the token/search path.
7. Revisit xRedWap if another egress becomes available.

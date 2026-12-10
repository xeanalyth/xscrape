# Auto backlog — archive

Historical record pruned out of [AUTO-BACKLOG.md](AUTO-BACKLOG.md)
on 2026-12-10. Open items live in the auto backlog; this file keeps the
resolved incidents, run history, yt-dlp audits and capability changelog so they
stay searchable. Nothing here is an active task unless the backlog links to it.

## Run history (2026-12-09 to 2026-12-10)

**2026-12-10 15:58 full run (new baseline).** The post-Aylo-deploy full suite
covered 107 package/site checks and finished with **175 passed, 0 failed,
5 known, 1 skipped**. The five known issues are BangBros and the two
HQPorner/xRedWap pairs. The run adds the ten Aylo-family Stash sites and the
`kink`, `manyvids`, `porntry` and `yousex` yt-dlp extractors to the daily
coverage. The pre-dawn failures had already cleared: `iafd` (origin 521/522),
`fuxxx`/`pornzog` search misses, the Pornhub/PRNvids 403s, `pornslash`'s HLS
master and `zenporn`'s timeout all passed here. The 00:55 run overlapped a
deployment and is not a baseline.

**2026-12-10 tag-helper deduplication.** The ten-line `_normalise_tag_list()`
wrapper that had been copied into 78 script scrapers was removed. Each scraper
now adds `_xscrape_shared` to `sys.path` once and imports
`normalise_tag_list` directly from `xscrape_common.tags`; call sites still use
the `_normalise_tag_list` alias, so scene results are unchanged. Manifests were
re-hashed. `_xscrape_shared/tests/test_tag_normalisation.py` now also rejects
any local `_normalise_tag_list` definition and requires the direct
`xscrape_common.tags` import plus the `_xscrape_shared` bootstrap, so the path
handling cannot quietly drift back into per-site copies. The original audit
also fixed `iporntv`, `faplane` and `vidzx` (latent `NameError` when a scene
had tags) and `torrent` (raw, un-normalised tag names).

**2026-12-10 Pornhub fix pass (deployed 14:50).** `get_token()`, scene search
and performer autocomplete now retry with `curl_cffi` impersonation on
403/429 (and connection failures) instead of returning an empty result; the
scene-page fallback is unchanged. Unit tests cover the token and search
retries. The installed Pornhub copy now matches the tree (`--stash` CLI,
manifest `a5419e66`) under the lowercase `pornhub` directory. A targeted live run of `Pornhub` and `prnvids` passed
4/4, and direct `performerByName`/`sceneByName` calls through the installed
scraper returned results. A post-deploy full run at 14:52 reported
**161 passed, 1 failed, 4 known, 1 skipped**; the single failure (`txxx`
yt-dlp) passed a targeted retest and was transient. The case-normalisation
deploy (all installed package directories now use their lowercase repository
names) was followed by a full run at 15:03: **163 passed, 0 failed, 4 known,
1 skipped**.

**2026-12-10 backlog pass (deployed 15:10).** Tag normalisation now lives in
`xscrape_common.tags` and runs at the `_stash_result()` boundary of every
active script scraper (plus 01tube/12milf), so tag names are title-cased,
acronyms preserved and case-insensitively deduplicated. StepRoleplay gained
`sceneByName`/`sceneByQueryFragment` by parsing its embedded lunr index.
ManyVids gained a vendored yt-dlp extractor. Pimpbunny scene and performer
images are fetched with TLS impersonation and returned as `data:` URIs, so
Stash no longer logs 403s. `bump_manifest_versions.py` now writes UTC dates.
A targeted live run of Pornhub, StepRoleplay, Pimpbunny, ManyVids and Eporner
passed 9/9 (StepRoleplay yt-dlp still skipped for its HLS 404).

**2026-12-10 tag-normalisation follow-up.** The backlog pass above assumed every
active script scraper normalised tags, but a full audit found three gaps:
`iporntv` called `_normalise_tag_list()` without defining or importing it, so
tagged scenes raised `NameError`; `faplane` and `vidzx` carried the same latent
bug in their performer-only fragments; and `torrent` emitted raw tag names. The
shared helper was added to all four, manifests were re-hashed, and
`_xscrape_shared/tests/test_tag_normalisation.py` now enforces tag
normalisation for every installed package and the `_xscrape_aylo` family path.
The remaining duplicated helper boilerplate is tracked in the auto backlog.

The 00:55 failures were then fixed or reclassified: `fuxxx`, `pornzog` and
`stiefmutter` pass after title-window search and lenient stdin fixes;
`kvs/sleazyneasy` had a Pinterest share URL saved as a scene URL and now has a
curated target; `pornslash` and `zenporn` were transient.

The original baseline before the first fix pass was 135 passed / 14 failed.

**2026-12-10 maintenance pass (pre-baseline).** Before the 00:55 run, this pass
added the plugin-registry guard test
(`tools/tests/test_ytdlp_plugin_registry.py`) and re-applied the Pornhub scene
cleanup. The 21:53 run above was the last complete pre-nightly baseline.
A targeted re-check on 2026-12-10 (`12milf`, `steproleplay`, `hqporner`,
`xredwap`) passed 3, reported the 4 known HQPorner/xRedWap failures and skipped
the steproleplay yt-dlp half, matching the known-issue entries. The deploy and
fresh baseline are on hold at the user's request (2026-12-10), so the
installer fixes and duplicate-directory cleanup take effect on the next
deployment.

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
  header). A Pornhub `--simulate` passed after the reload, confirming the local
  extractor still loads under the nightly; the full suite was not re-run. The
  nightly is a development build, so roll back with `upgrade_ytdlp.py --version
  2026.12.06` if a stable install is preferred.

### Nightly re-audit (2026-12-10, 2026.12.8.232658 → 2026.12.9.232724)

The installed nightly was one build behind: stable is still 2026.12.06, so the
venv was upgraded on the nightly channel with
`.opencode/skills/ytdlp-upgrade/scripts/upgrade_ytdlp.py --channel nightly`
(`2026.12.08.232658` → `2026.12.09.232724`). Delta from
`extractor_diff.py`, including core files:

- **Added/removed extractors:** none.
- **Modified extractors (1):** `xhamster`. The official extractor replaced the
  hex ciphertext path with the base64 scheme (`decode_base_n`, a custom 64-char
  table, `_KEY = 1237489019`, `_ORDER = [4, 5, 1, 0, 2, 3]` and six new
  keystream algorithms). It also dropped the `__needs_testing` marker on HTTP
  formats.
- **Core changes:** `update.py` (release-check handling) and `version.py`
  (version string only). Neither affects extraction.
- **xscrape impact: `xhamster` only.** `bigvideo` and `prnvids` merely rewrite
  their own embeds to `xhamster.com` URLs, so they inherit the same extractor.
  No Stash scraper is affected, because the Stash metadata path does not use
  yt-dlp.

**Correction to the 2026-12-09 audit:** the earlier "xHamster — legacy ciphertext
delegates to the bundled handler" note is no longer valid. The local plugin's
cipher constants and algorithms already matched the new official base64 scheme,
but its hex fallback relied on upstream's `_decipher_format_url`, which upstream
deleted in 2026.12.09. Under the new release, legacy hex sources fell through to
the base64 decoder and raised `UnicodeDecodeError: 'utf-8' codec can't decode
byte 0x9c` (or returned an "Unable to decipher URL" warning). xHamster still
serves hex ciphertext on older pages and embedded players, so six offline tests
(mobile HLS, mobile-fallback extraction, thumbnail search upgrade, HTTP-only
formats) failed against the upgraded venv.

Action taken: ported the removed hex path into
`xhamster/yt_dlp_plugins/extractor/xhamster.py` as module-local helpers
(`_legacy_cipher_stream` for algorithms 1-7, `_decipher_legacy_hex`, plus the
URL-with-ciphertext-segment handling). `_decipher_format_url` now decrypts bare
hex, hex path segments and base64 locally and no longer calls the upstream
handler. The full offline suite passes, and a live `--simulate` against
`https://xhamster.com/videos/malena-morgan-and-sara-jaymes-dirty-talk-sex-13243843`
reported `XHamster+local`, 773 s, 720p.

getdown state: the venv was force-reloaded with user approval; the daemon
reported 41 active downloads that were interrupted and requeued. No live retest
of the mobile hex fallback was run — it is only reachable when the desktop page
exposes no formats, and the offline fixtures cover it. The upgrade stays on the
nightly channel; roll back with `upgrade_ytdlp.py --version 2026.12.06` for a
stable install.

### Local-to-upstream replication audit (2026-12-09)

Snapshot: yt-dlp nightly `2026.12.08.232658`, 68 local extractor modules
(82 public IE classes). Fourteen modules have a current official counterpart;
the other 54 target sites that no longer ship an extractor upstream, so they
are xscrape-only, not replications. `disabled/spankbang` also mirrors an
official extractor but is not deployed.

Method: compare the local class with the official class in
`yt_dlp/extractor/<module>.py`, then run both on the live target. Official runs
used `YTDLP_NO_PLUGINS=1`; local runs used a temporary `XDG_CONFIG_HOME` because
`--plugin-dirs` does **not** disable the user plugin tree (a stale installed
copy otherwise shadows the repo file — that produced false TNAFlix failures).
"Identical" below means the same id, title, duration, thumbnail and format
count/qualities on the sampled URL.

| Package | Official | Local-only capability | Upstream-only capability | Live local / upstream | Verdict |
| --- | --- | --- | --- | --- | --- |
| beeg | `BeegIE` | Strips the leading zero for the facts API and thumbnail; split facts/formats helpers | — | pass / fail (`NoneType.items`) | keep |
| drtuber | `DrTuberIE` | Player-config parsing and `Referer` headers | — | pass / fail (`list indices…`) | keep |
| eporner | `EpornerIE` | Testable hash/source helpers | Same URL and format coverage | pass / pass, identical | **clone** |
| myvidster | `MyVidsterIE` | Native API + HLS, `mobile`/`vsearch` URLs, Origin/Referer | Only delegates to the generic extractor | pass / fail (unsupported host) | keep |
| nuvid | `NuvidIE` | `Referer` header | Search support | pass / pass, identical | **clone** |
| pornflip | `PornFlipIE` | HLS/MP4 fallbacks and detail parsing | DASH/mpd path (fails live) | pass / fail (`mpd_url`) | keep |
| pornhub | `PornHubIE` | Scene-focused, no PhantomJS dependency | Playlists/users/channels, premium, netrc, PhantomJS challenge | pass / pass, identical scene | **clone (scene subset)** |
| redtube | `RedTubeIE` | — | — | pass / pass, identical | **clone** |
| tnaflix | `TNAFlixIE` | `<source>` parsing, `player.tnaflix.com` | Empflix/MovieFap network classes | pass / pass, identical | **clone** |
| txxx | `TxxxIE` | `embed2/`, `txxx.me` host | 15-site KVS network (hclips, hdzog, upornia, vjav, vxxx…), richer metadata | timeout / timeout (proxy) | keep (coverage) |
| xhamster | `XHamsterIE` | Base64 cipher support and format fixups | Browser impersonation, user pages | pass / fail (no formats) | keep |
| xnxx | `XNXXIE` | 240p format, JSON-LD/API parsing, `upload_date`, `.es`/`.gold`/embedframe hosts | — | pass / pass; local adds 2 formats | keep |
| xvideos | `XVideosIE` | 240p format, JSON-LD/API parsing, `upload_date`, locale subdomains | Larger test suite | pass / pass; local adds 2 formats | keep |
| zenporn | `ZenPornIE` | Locale prefix (`/xx/video/…`) and Referer | Base64 video-URL decoder (different API) | fail / fail (proxy 503) | inconclusive |

Verdicts:

- **Redundant today (5):** `eporner`, `nuvid`, `pornhub` (scene only), `redtube`,
  `tnaflix`. Upstream produced the same output on the sampled targets, so these
  could be deleted and rely on upstream. They also duplicate maintenance.
- **Keep (8):** `beeg`, `drtuber`, `myvidster`, `pornflip`, `xhamster`, `xnxx`,
  `xvideos`, `txxx`. Each either fixes a live upstream failure or adds real
  coverage (cipher, API/HLS fallback, extra qualities/metadata, embed2).
- **Inconclusive (1):** `zenporn` — both sides failed through the proxy, so
  re-test before deciding.
- **Policy caveat:** yt-dlp has already removed several adult extractors
  (`motherless`, `sharevideos`, `xanimu`, `goshgay`, `snotr`). Deleting the five
  redundant clones is safe *today* but loses removal insurance; keeping them
  means re-syncing when upstream changes. If they stay, record the upstream
  version they were pinned to.
- **Decision (2026-12-10): keep all five as removal insurance.** The clones stay
  even though upstream matches today, because upstream adult extractors get
  removed. Pornhub, RedTube, Eporner and TNAFlix READMEs now record yt-dlp
  2026.12.06 as their pinned upstream; add the same note for Nuvid/Thumbzilla
  when they are next touched. Re-sync the pair above when a live extraction
  regresses against a newer yt-dlp.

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
- **Stash cleanup applied (2026-12-10):** all 18 scenes above were re-scraped
  and updated. Performers and tags that already existed in Stash were merged
  into the scenes; existing fields were preserved. Backup:
  `logs/backups/pornhub-scene-cleanup-20261210-002800.json`.
  - The same merge was re-run later on 2026-12-10 (backup
    `logs/backups/pornhub-scene-cleanup-20261210-003858.json`) to pick up any
    inventory added between passes. Every scene still resolves its Pornhub URL
    and merges only names already present in Stash; no data was deleted or
    overwritten. Current state:
    - **Tags: done (2026-12-10).** All scraped tag names were resolved. 32
      new tags were created and 61 matched existing canonical tags through
      Stash aliases (`Anal` → `Anal Sex`, `Blonde` → `Blond Hair`,
      `DP` → `Double Penetration (DP)`, `Group` → `Group Sex`, …); alias
      mappings were reused rather than forcing duplicates. Backup:
      `logs/backups/pornhub-data-backfill-20261210-012707.json`.
    - **Performers: done (2026-12-10).** `Eufrat` linked to `Eufrat Mai`
      (1133) and `Yhivi` to `Yhivi Kim` (1444); `Adam Eve and Steve`,
      `Braislee Adams`, `Wiska`, `Robin lovely` and `Mischel Lee` were created
      and attached. Same backup covers the created records.
    - **Malformed tags: done.** `11895` was merged into the existing `Slim`
      (345) on scene 7490 and destroyed; `11896` was replaced on scene 7491 by
      its canonical alias `Romance` (711) and destroyed.
    - **XPath duplicates: fixed.** `sceneByURL` and `sceneByFragment` now run
      through the script, so the whole page is parsed once with
      case-insensitive dedupe; the now-unused `sceneScraper` XPath block was
      removed. A live scrape of `ph59fc6d2be90ab` returns 21 tags, all 21
      casefold-unique.
    - Scene `4595` re-scraped 0 performers on both passes, so the page itself
      exposes no cast; there is nothing for the scraper to add.
    - Scenes whose scraped performer names all existed in Stash now carry the
      full scraped cast: 604, 4621, 4483, 4311, 2757, 4338, 4365, 2460, 2517
      and 2789. The unmatched tags listed above are still excluded there.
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

- **BoyFriendTV** is a new Stash package for `boyfriend.tv`,
  `boyfriendtv.in` and its mirrors (`bftv.tv`, `boyfriendtv.net`,
  `boyfriendtv.org`, `boyfriendtv.fun`, `boyfriendfans.com`,
  `boyfriendstar.com`, `boyfriendfan.com`). Scene URL/name/fragment and
  query-fragment actions read the schema.org `VideoObject` block for title,
  tags, thumbnail, duration, upload date and performers; performer URL/name and
  fragment actions read the `ProfilePage`/`Person` graph plus the info box for
  height, eye/hair colour, ethnicity and circumcision. A local `BoyFriendTVIE`
  yt-dlp plugin returns the signed MP4/HLS sources from the player. The site
  age-gates Australian egresses through AgeVerif and Cloudflare-challenges the
  shared NL proxy, so the live target is tracked as a known issue until a
  verified `BOYFRIENDTV_COOKIES` session or a residential proxy is available;
  offline parsing is covered by archived scene/performer/search fixtures.
- **Faplane and VidZX performer support** now covers `/model/<slug>` pages with
  `performerByURL`, `performerByName` (slug lookup plus the
  `/api/v1/models?limit=200&sort=name` index) and `performerByFragment`. Fields:
  name, URL, avatar/cover, bio, gender, country, ethnicity, eye/hair colour,
  height, weight, measurements, fake tits, tattoos, piercings and career dates.
  Scene pages still do not link models, so scene actions are unchanged and
  scene-to-performer attachment is not possible.
- **HGF network downloads** now have local yt-dlp extractors:
  `BiGuysFuckIE`, `HotGuysFuckIE` and `SugarDaddyPornIE`. They read
  `api.hotguysfuck.com/api/video?slug=<slug>` with the catalogue `SITE` header
  and expose the public trailer HLS plus any session streams. Scene URLs are
  `/video/<slug>` on each host; model pages and embeds are not matched. All
  three pass the live harness.
- **LoyalFans** is a new Stash package. It reads the public SPA JSON endpoints
  (`/api/v2/profile/star/<creator>/` and
  `/api/v2/social/timeline/<creator>?limit=20&page=N`) for scene URL and
  performer URL actions: title, post text, date, poster, duration, labels,
  hashtags, creator as studio/performer, and public profile bio/avatar. The
  endpoints require browser `User-Agent`/`Referer`/`Origin` headers (otherwise
  HTTP 403); the max timeline page size is 20. No title/name search exists, so
  `sceneByName` and `performerByName` are intentionally not exposed. Live
  target: `https://www.loyalfans.com/cosplaycougar/video/forget-diamonds-1850281518583`.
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
  TNAFlix adds a `<video><source>` parser and `player.tnaflix.com` support on
  top of the legacy signed `.fid` XML path. The official extractor also passes
  the current target, so the local copy is a fallback rather than a fix.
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

Stash data cleanup is pending and must be handled separately; this change did
not delete or edit any Stash data:

- tag id `11895`, name `'199760': {'title': 'Slim'` — attached to scene `7490`
- tag id `11896`, name `'191032': {'title': 'Romantic'` — attached to scene
  `7491`

### Tag normalisation policy (2026-12-10)

All scraped tag names should be whitespace-normalised and title-cased before
being sent to Stash, with common acronyms preserved (`HD`, `POV`, `BBC`,
`BDSM`, `DP`, `DVP`, `BBG`, `FFM`, `4K`, …), numeric ranges kept (`18-25`) and
word hyphens turned into spaces (`blow-job` → `Blow Job`). Case-insensitive
deduplication happens after normalisation so `Anal`/`anal` cannot both be
returned.

Pornhub initially implemented this in `normalise_tag_name()`; its 18 cleaned
scenes also had **36 existing Stash tags renamed** to the same convention (e.g.
`hd porn` → `HD Porn`, `khloe kapri` → `Khloe Kapri`, `cum on chest` →
`Cum On Chest`). The helper now lives in `xscrape_common.tags` and every
active script scraper applies it through `_stash_result()`, including 01tube
and 12milf, which previously had no normaliser. `_xscrape_shared/tests/
test_tags.py` covers the helper and the live suite checks the installed
scrapers.

### Long library titles defeat name search (fuxxx, pornzog, myvidster)


Full library titles (with site suffixes, cast lists and punctuation) returned
no results on three sites even though shorter queries found the exact scene:
`To Step Sis ... With Lily Cherry, Chloe C` (fuxxx) and
`Living my BI sexual Fantasy with Wolf Hudson and Naomi Nash` (pornzog) both
resolve with the first 6-11 words. All three now generate progressively shorter,
punctuation-free query variants and only accept a hit whose normalised title is
an exact/prefix match or has >= 0.75-0.7 similarity, so unrelated search hits
are not returned as scenes. MyVidster's search is loose enough that it now
exposes no `sceneByName` at all.

### Stiefmutter stdin with unescaped quotes

Stash sent a `sceneByName` payload containing `FAMILYXXX - "My Hot Stepmom …"`
with inner quotes unescaped, so `json.loads` failed and the script emitted no
JSON (`EOF` in Stash). `parse_stash_input()` now falls back to extracting the
`name`/`url`/`title`/`filename` value from the raw object. This is the same
class of Stash input quirk as the Rocco Siffredi trailing-backslash crash.

### ~~Pornhub tags duplicated by case~~ (resolved 2026-12-10)

`sceneByURL` used `pornhub.yml`'s XPath scene scraper, which returned both
category and tag labels (`Amateur`/`amateur`, `Anal`/`anal`, …). `sceneByURL`
and `sceneByFragment` now run through `pornhub_scraper.py`, which parses the
page once and deduplicates case-insensitively; the unused `sceneScraper` XPath
block was removed. Live scrape of `ph59fc6d2be90ab` now returns 21 tags, all
casefold-unique.

Priority: none.

## Resolved live failures

### ~~WapBold — apex host fails TLS and breaks search~~ (fixed 2026-12-11)

The scraper used `https://wapbold.com` as `BASE`, but the `.com` apex stopped
completing TLS handshakes (`TLSV1_UNRECOGNIZED_NAME`) and `www.wapbold.com`
served a 3 KB parked page with no search cards. `wapbold.net` was the live site
and returned the full search results. Because search and relative links were
built from `BASE`, `sceneByName` and `sceneByQueryFragment` always returned
empty.

`BASE` is now `https://wapbold.net`. A `_site_url()` helper rewrites legacy
`wapbold.com`/`www.wapbold.com` scene URLs to `.net` before fetching, so old
Stash scene URLs still work. The yt-dlp plugin performs the same rewrite, and
the YAML `Referer` header now uses `.net`. Tests cover the search host, the
legacy `.com` scene rewrite and the yt-dlp download URL; the manifest was
bumped to `fea0e050`.

Verified on 2026-12-11: GraphQL title search returned `Delicious Latina Fucked
By Her Stepbrother` (2026-11-25), the CLI scraped a legacy `.com` scene URL and
returned the canonical `.net` URL, and `yt-dlp --simulate` on that `.com` URL
returned the title, 788 s duration and `mp4` after one transient HTTP 522.

### ~~RealityLovers — slow four-domain search surfaced as script EOF~~ (fixed 2026-12-11)

`scene_search()` ran four domain searches through a thread pool with a 30 s
timeout and three attempts per request, so a slow or flapping proxy pushed a
single title lookup past the Scrape Orchestrator's 45 s preview deadline.
Stash cancelled the script before it printed anything, which surfaced as
`could not unmarshal json from script output: EOF` at 02:27:49 (45.1 s after
the preview started). The search also discarded every domain's results as soon
as one domain raised.

Search now uses an 8 s per-attempt budget with two attempts, and each domain is
collected independently so one failure yields partial results. The detail and
performer paths use a 20 s timeout with two attempts, keeping every action
inside the 45 s orchestrator deadline. A regression test makes one domain raise
`ScraperError` and asserts the other three still contribute. Live `sceneByName`
for the scene 2847 title returned `[]` in 2 s on 2026-12-11.

Later EOF lines labelled `RealityLovers` at 03:10:30 and 03:10:35 carried an
xRedWap search URL and are false collector attributions, not a recurrence of
this timeout. Retest with a direct `sceneByName` before treating a future
`RealityLovers` label as this fix regressing.

### ~~TPorn — intermittent 404 on a search redirect~~ (fixed 2026-12-11)

The 02:27:57 search for `MissesGrey an Der Wand Bestraft ruepalazzo` returned
`curl: (22) The requested URL returned error: 404`. The same query returned
HTTP 200 and the matching video moments later, so this was a transient redirect
miss, not a parser change.

`http_text()` now retries 404/429/5xx responses and timeouts once with a short
backoff; genuine 4xx errors still fail immediately. The per-request timeout is
25 s so two attempts stay inside Stash's 60 s script limit. Tests cover the
retry and the no-retry 400 path. Live `sceneByName` returned the expected
`MissesGrey - An der Wand bestraft!` result on 2026-12-11.

### ~~Rule34Video — title-ending digits treated as a video id~~ (fixed 2026-12-11)

`scene_from_fragment` applied the `VIDEO_ID_RE` shortcut to the fragment
`title` as well as the filename, so a title-only `sceneByQueryFragment` whose
title ended in a 5-18 digit run (for example `Threeway facefucked sub gags on
maledom cock 8382530`) was fetched as `https://rule34video.com/video/8382530/`.
That URL returned HTTP 404 and the script aborted before `scene_for_title` ran.
Observed in the interactive session at 01:57:03 and 01:58:04.

The numeric-id shortcut now applies only to `code`, `filename` and real scene
URLs. A title that is *only* a 5-18 digit id still resolves as a video id; a
title with words followed by a number goes through the title search. Regression
tests cover both the trailing-number title and the bare-numeric title, and the
package manifest version was bumped.

### ~~SexyHub — title-only `sceneByQueryFragment` raised `KeyError: 'id'`~~ (fixed 2026-12-11)

The first-party `sexyhub` script passed title-only query fragments straight to
the community `AyloAPI.scene_from_fragment`, which reads `fragment['id']` for a
debug log line. Stash omits `id` for title-only fragments, so the call raised
`Operation sceneByQueryFragment failed: 'id'` and returned `{}`. The shared
`_xscrape_aylo` dispatcher already injects an empty `id`; SexyHub has its own
dispatch and missed it.

`stash_action` now adds `id: ""` when the fragment has none. Two stubbed-module
tests cover the title-only and URL cases. Verified live after reload:
`scrapeSingleScene(source: {scraper_id: "sexyhub"}, input: {scene_input:
{title: "Eating Ass And Fucking In The Hallway"}})` returns the scene with date
`2014-03-27`, and the log reports a 100% similarity match on `danejones`.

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

### ~~IAFD — origin returns HTTP 521~~ (recovered 2026-12-10)

The 2026-12-10 baseline tested
`https://www.iafd.com/title.rme/id=de9a3864-28a9-4adf-a6cc-6e645760da21` and got
`curl: (22) ... 521` from the origin (Cloudflare "web server is down"). A
retest at 14:54 passed; the scraper was unchanged, confirming site
availability rather than a parser regression.

Priority: none.

### ~~PornSlash — player placeholder regression~~ (recovered 2026-12-10)

`https://www.pornslash.com/watch/P1xNo765gwa` again served a player that called
`fetch("https://test.com")` and `/media/report`, with no HLS master in the page
or embed. A retest at 14:54 passed and resolved five formats on both the Stash
and yt-dlp paths, matching the earlier self-recovering behaviour.

Priority: none.

### ~~Qorno — library performer URL points at a placeholder~~ (resolved)

The failing target was `https://www.qorno.com/pornstar/x`. The curated target is
now `https://www.qorno.com/pornstar/brandi-love`, and the 21:53 full run passed
`performerByName` ("Brandi Love"). The package itself was never broken; only the
target was. Keep the 404-as-no-result behaviour when touching the scraper.

Priority: none (test data).

### MyVidster — `sceneByName` returns loosely related bookmarks

MyVidster's search is word-based and returns unrelated bookmarks for almost any
query: "Well oiled hole welle fucked hole" returned "Rough Love Spunk Mouth
Ladyboy", and "Well oiled hole" returned several unrelated Hayden Harding
bookmarks. The 21:53 run's "pass" with a short query was therefore a false
positive.

`myvidster_scraper.py` now builds progressively shorter/punctuation-free
queries (full title, text before `|`, 8/6/4-word windows) and only accepts a hit
whose title is an exact/prefix match or has >= 0.7 similarity; otherwise it
returns no scene. Unit tests cover the variant generation, the loose-hit
rejection and the no-result case. After deploying, both the "Well oiled hole"
and MateoTomas library titles correctly returned no scene instead of a false
match.

Because no library title actually resolves, `sceneByName` was removed from
`myvidster.yml`; URL and fragment scraping (with a URL) remain. The package now
uses a `Referer` driver header and keeps strict matching for the fragment title
fallback.

Priority: none for the false-positive bug; bookmark title search remains an
inherent site limitation.

### ~~PornMegaload — `performerByName` returns nothing for "Ace Bigs"~~ (resolved)

The 21:35 targeted run used "Ace Bigs"; the curated target is now "Abby North"
(`/porn-models/Abby-North/7850/`), which passes in the 21:53 full run and in the
dry-run resolver. "Ace Bigs" does have a PornMegaload page
(`/male-performer/Ace-Bigs/9508/`), so if that name is restored the scraper
should be checked against the male-performer URL pattern.

Priority: none (test data).

### ~~PornOne — invalid library target times out~~ (resolved)

The `...-porn-videos-99999/` placeholder is no longer used. The curated
performer is Abella Danger (`/abella-danger-porn-videos-5686/`), which passes
the 21:53 full run; the harness also resolves real library scenes. Keep the
curated URL and the fail-fast timeout idea as a separate improvement.

Priority: none (test data).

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

## Capability gaps closed (2026-12-10)

### YouJizz package (2026-12-11)

YouJizz had no Stash scraper at all (no local package and no community copy),
although the library already held scenes including an embed URL. Added
`youjizz/` as a first-party script package: scene URL/name/fragment/
query-fragment with JSON-LD metadata, tag-list parsing, and embed-id
resolution through the site search. There are no performer pages, studio,
group or gallery data on the site, so those actions are intentionally omitted.
The bundled `YouJizzIE` covers media (720p). Verified live through GraphQL and
`live_plugin_tests.py`.

### Community scraper adoption wave (2026-12-11)

The 2026-12-11 triage produced five community-scraper failures. Per the
standing order none were patched in place; all were resolved by adoption or by
retiring a redundant copy:

- **YouPorn** — rewritten as `youporn/` (scene + performer actions, title
  search, no local yt-dlp plugin because the bundled extractor works).
- **Rule34Video** — rewritten as `rule34video/` with a local yt-dlp plugin.
- **pornolab** — rewritten as `pornolab/` (scene + `groupByURL`); confirmed
  that Stash has no `groupByFragment` definition field, so the YAML declares
  only the supported actions.
- **KinkMen / KinkTrans** — already covered by the first-party `kink` package
  (all three kink.com domains, scene and performer actions, both fragment
  operations); the community copies moved to `scrapers-disabled` and the index
  was reloaded.

All community directories were moved out of the scrapers tree and the index
reloaded; `live_plugin_tests.py --package ...` passed for each package.

### Group scrape path now covered by the live suite (2026-12-11)

The harness previously ran a `groupByURL` test only when a package had no
scene/performer URL action, so the group path was never exercised for
`adultfilmindex`, `iafd` or `pornolab`. It now schedules the group test in
addition to the package's scene/performer test. The first runs found a real
bug: IAFD's group output used an integer `duration` and a `performers` list,
which Stash's `ScrapedMovie` struct rejects (`cannot unmarshal number into Go
struct field ScrapedMovie.duration of type string`). `iafd.group_fragment()`
now returns a string duration, omits performers and has a regression test.

### Gallery scrape path now covered by the live suite (2026-12-11)

`galleryByURL` is now scheduled alongside the scene/performer test, and the
gallery target defaults to the scene URL when it matches the package's
`gallery_urls` (Aylo galleries share the scene URL). `SexyHub` passed the new
gallery test on `danejones.com/scene/4218491/...`. `yaml_url_patterns` also
reports gallery patterns now, with a unit test.

The HotGuysFuck-network extractors (`BiGuysFuck`, `SugarDaddyPorn`,
`HotGuysFuck`) now exist and pass the live harness. `ManyVids` gained a
vendored copy of the official extractor (2026.12.08 snapshot) and passes a
live `--simulate` run; it returns paid videos as preview-only with a warning,
matching upstream. These published packages still have no local yt-dlp
extractor:

#### ~~Loyalfans — no scraper for the Angular SPA~~ (implemented 2026-12-10)

Implemented as `loyalfans/` (see Added capabilities). It uses the public profile
and timeline JSON endpoints with browser headers and covers `sceneByURL` and
`performerByURL`. There is no public title/name search endpoint, so those
actions are intentionally omitted. The timeline limit is 20; 24+ returns HTTP
400. Paid/DRM media is not fetched.

Priority: none.

### ~~Missing scene-name search — StepRoleplay~~ (implemented 2026-12-10)

StepRoleplay's `/search/?q=` page is empty because the real search runs against
a client-side lunr index embedded in `/css/lunr-search-all.js`. The scraper now
downloads that index, scores the embedded `window.pages` titles against the
query, and fetches the top matches from their `/video/<slug>/` URLs. Those URLs
redirect to the canonical `/videos/<id>/<slug>/` page, so `sceneByURL`,
`sceneByName` and `sceneByQueryFragment` all return full metadata.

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

## Resolved non-scraper log findings

- **~~getdown `[stash].tag_name` deprecation~~ (resolved 2026-12-11).**
  `config.toml` now sets `tags = "scraped"` and no longer defines `tag_name`;
  the last deprecation warning in `downloader.log` is from 2026-12-09.

- **~~Pimpbunny poster image returns 403~~ (resolved 2026-12-10).** Stash
  logged `Could not set image using URL
  https://pimpbunny.com/contents/videos_screenshots/629000/629731/preview.jpg:
  http error 403` repeatedly. The CDN rejects plain HTTP clients but serves the
  image to `curl_cffi` with TLS impersonation. `pimpbunny_scraper.py` now
  fetches scene and performer images that way and returns a `data:` URI, with
  the original URL as a fallback. Scene-list images are omitted because the
  selected result is re-fetched with its full image. Verified through Stash:
  `scrapeSceneURL` now returns an inline JPEG.
- **Pornhub thumbnail 504 (transient).** `thumbs.externulls.com/.../0.jpg`
  returned HTTP 504 once at 04:18; the Pornhub scene still scraped and the
  same host passed in other runs. Ignore unless it recurs.
- **HotGuysFuck and ManyVids INFO `loadURL` lines** (`api.hotguysfuck.com`,
  `api.manyvids.com`) in the 04:17 window are normal API page loads, not
  warnings.

- **Aylo family replacement (2026-12-10).** The community BangBros, Brazzers,
  Czech Hunter, Gay Wire, LetsDoeIt, Mofos, MyPervyFamily, Reality Kings,
  TouchMyWife and Why Not Bi scrapers were replaced by the local `_xscrape_aylo`
  family and ten site packages. The old community directories were moved to
  `/root/.stash/.community-backup/` so Stash does not load duplicate scrapers.
  Targeted live tests passed for nine of the ten. **BangBros remains a known
  upstream issue:** the Aylo catalogue accepts the site token but answers
  `{"code": 2115, "message": "Cannot process entity."}` for its release ids,
  and the brand is absent from the catalogue list. Revisit when Aylo restores
  the BangBros catalogue or use an HTML fallback.

- **getdown → Stash authentication outage (resolved):** from 11:28 to 20:58
  getdown logged 401 Unauthorized against `http://10.10.10.6:9999/graphql`
  (3,124 occurrences) and then `Could not check Stash job queue: Authentication
  error` (781), backing off with `Stash busy with unknown number of task(s)`.
  A getdown restart/credential refresh at ~20:59 restored normal `STASH START`
  / `STASH SCENE` calls. If it recurs, check getdown's Stash API key and Stash's
  API key settings before blaming scraper code.

- **~~Pornhub performer-search token fetch~~ (resolved 2026-12-10):** one
  warning, `Failed to retrieve token for performer search`, at 21:35. The
  homepage token request was likely redirected/blocked. `get_token()`, the
  autocomplete call and `_search_once()` now share `_get_with_retry()`, which
  retries 403/429 responses and connection failures with `curl_cffi`
  impersonation. Covered by the Pornhub unit tests.
- **Beeg cover cache 404:** Stash logged
  `Could not cache thumbnail for https://beeg.com/-0562581717318952:`. The
  trailing colon is not part of the scraper's `thumbs.externulls.com` image URL,
  so this is cover/URL cleanup rather than a Beeg metadata failure.
- **~~Unattributed script EOF / signal killed~~ (resolved 2026-12-10):**
  `could not unmarshal json from script output: EOF` and
  `Plugin returned error: signal: killed` carry no scraper name. The collector
  (`tools/scraper_logs.py`) now remembers the latest `loadURL`/scrape context
  and attaches it to those entries within a 180-second window: the event gains
  an `attribution` object with the scraper (when known), URL, context timestamp
  and age, and the event is reclassified as `scraper_error`. Older context is
  deliberately ignored so a stale URL is not blamed. Covered by
  `tools/tests/test_scraper_logs.py`. The original 21:49-21:57 burst overlapped
  concurrent live runs and a queue backlog; re-check with the new attribution
  during the next idle-queue run.

## Resolved test-data findings

- **~~Installed Pornhub scraper behind the working tree~~ (resolved
  2026-12-10 14:50).** The installed Pornhub and SexyHub copies were refreshed
  and now use the `--stash <camelCase action>` argparse interface, matching
  the tree. Pornhub also moved from `Pornhub` to the lowercase `pornhub`
  directory, matching the repository and every other installed package. The 01:28 `invalid choice: 'sceneByURL'` burst came from the older
  installed Pornhub script; retest against the deployed copy before filing a
  CLI error. Every active package was also audited: all YAML script actions
  pass `--stash` with a camelCase operation and each target script supports
  that operation. Only the release-excluded `torrent` package and the
  `.community-backup/` copies keep their old positional/kebab interfaces.

- `kvs/sleazyneasy` had a Pinterest share URL saved as a scene URL; a curated
  canonical scene target is now in `tools/live_targets.toml` and passes.

- `bigvideo` yt-dlp delegates to the source host; after the xHamster ciphertext
  update it resolves formats again.

## Repository and tooling findings (resolved)

- **~~getdown status socket survived `os.execv` reloads~~ (resolved 2026-12-11).**
  `start_status_server()` now calls
  `os.set_inheritable(server.fileno(), False)` before starting the accept
  thread, so the listening socket is closed across a plugin reload instead of
  leaving an old listener bound to port 7093. Rechecked after the 03:27 reload:
  `ss` shows a single listener, `/api/status` returns 200 in under 4 s and the
  daemon uptime restarts from zero. The change lives in the local (uncommitted)
  `~/getdown/getdown.py`; it still needs to go upstream.

- **~~Manifest version drift~~ (resolved 2026-12-10).** `pornone`, `pornhub` and
  `someporn` had `version:` values that no longer matched the SHA-256 of their
  manifest `files`, and the builder used to abort on the first one.
  `build_release.py --check` validates every manifest and reports all mismatches
  together; `tools/bump_manifest_versions.py` now recomputes them (writing
  `version` and `date`, or `--check` to fail without writing) and has regression
  tests. It keeps all-digit hashes as strings (PyYAML's default loader would
  otherwise turn `00000000` into an integer). Run the bump tool after changing
  packaged files, then `build_release.py --check` (the bump tool also checks
  packages the builder excludes from releases).
- **`docs/SUPPORTED-FEATURES.md` drifted silently.** The last committed matrix
  said 79 enabled / 62 yt-dlp / 76 Stash; the tree was at 82 / 64 / 81, and is
  now 83 / 71 / 82 after the LoyalFans package, HGF-network extractors and
  Faplane/VidZX performer actions. The generator has `--check`, and the Test
  workflow fails when the file is stale; regenerate with
  `python3 tools/build_feature_matrix.py`. The matrix is current as of the
  2026-12-10 01:09 run.
- **`iporntv` is now a normal published package (2026-12-10).** It was excluded
  in both `[exclude] directories` and `[exclude] ids` since the initial tooling
  commit with no recorded reason, while still being installed and tested
  locally. It has been removed from those lists: the build, index and catalog
  now include it, its script routes the Stash response through `_stash_result()`,
  the output contract test covers it, and its manifest version is kept current.
  `SUPPORTED-FEATURES.md` no longer labels it local-only.
- **~~The dev host has no `python`/`pytest` on PATH~~ (resolved 2026-12-10).**
  `tools/test.sh` selects `$XSCRAPE_TEST_PYTHON`, then the getdown virtualenv,
  then `python3` with pytest, and finally falls back to
  `uv run --no-project --with ...`. Use `./tools/test.sh` (it forwards pytest
  arguments) instead of remembering the long `uv` command.
- **The new-package burst needs a versioning pass.** Several manifests were
  re-hashed during this work; `build_release.py --check` now passes for all
  81 manifests. Re-run it before the next release build after any packaged
  file changes.

- **~~Live harness could not reach Stash with proxy env exported~~ (resolved
  2026-12-10).** `tools/live_plugin_tests.py` used `urllib.request.urlopen`,
  which honours `HTTP(S)_PROXY` and does not understand CIDR entries in
  `NO_PROXY`, so `10.10.0.0/16` was ignored and GraphQL calls went through the
  proxy (HTTP 403). The harness then reported every package as "scraper not
  installed in Stash" even though `listScrapers` returned them. `graphql()` now
  uses a proxy-free opener for the local Stash endpoint, and a regression test
  covers it. A 2026-12-10 targeted run afterwards executed the Stash half of all
  four checked packages.
- **Case-variant duplicate scraper directories.** `BiGuysFuck`/`biguysfuck` and
  `SugarDaddyPorn`/`sugardaddyporn` both existed under the Stash scrapers tree,
  so Stash registered the same actions twice. `install-scrapers.sh` now
  installs every package under its repository directory name (all lowercase)
  and removes any case-variant sibling, falling back to `docker exec rm` for
  root-owned copies. The 2026-12-10 deploy removed the last one, `Pornhub`,
  leaving only `pornhub`.
- **~~No plugin-registry guard.~~ (resolved)** A single public `*IE` class with
  a missing or non-string `_VALID_URL` used to break URL matching for unrelated
  extractors (the TNAFlix base-class incident).
  `tools/tests/test_ytdlp_plugin_registry.py` now loads every plugin module and
  checks the registered `_VALID_URL`, module classes and filename uniqueness,
  and runs the merged tree through the yt-dlp CLI (`--load-info-json`, so the
  check is offline and CI-safe) to prove every local class is registered. The
  per-package live `yt-dlp --simulate` run already happens daily in
  `tools/live_plugin_tests.py`; GitHub runners cannot reach these sites, so it
  is not duplicated in CI. Note that on yt-dlp 2026.12.08 `--list-extractors`
  runs before plugin loading and cannot be used as the registration check.
- **`--plugin-dirs` does not isolate a plugin tree.** yt-dlp still loads the
  user plugin directory (`~/.config/yt-dlp/plugins`) unless `XDG_CONFIG_HOME`
  is redirected or `YTDLP_NO_PLUGINS=1` is set. Comparing a repo plugin against
  upstream with only `--plugin-dirs` loaded a stale installed copy and produced
  false failures (TNAFlix). Use a temporary `XDG_CONFIG_HOME` for repo-only
  runs and `YTDLP_NO_PLUGINS=1` for the official extractor.

## Package additions moved out of the open backlog (2026-12-11)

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



# yt-dlp IE roadmap

Research date: 2026-12-03

Status: the quick wins, local overrides and new-site IEs from this roadmap were
implemented. It is retained as a decision record: see **Implemented** for the
file layout and live-verification notes, and **Not built** for the candidates
that were deliberately skipped.

Scope: which yt-dlp `InfoExtractor` plugins ("IEs") are worth building next for
this collection. "IE" is yt-dlp's name for a site extractor; it has nothing to do
with Internet Explorer.

Method:

- yt-dlp `2026.11.23` (the version in use at the time), including its built-in
  extractor list and generic/html5 fallbacks.
- Public traffic snapshots (Semrush-derived, WebTraffic.cc) for rough priority.
- Live page/player probes against each candidate, without downloading media.

Traffic numbers are third-party estimates and move a lot. Use them for ranking,
not as facts.

## TL;DR

There are two different kinds of high-value work:

1. **Local overrides for the biggest sites whose upstream extractors are failing**
   (XVideos, XNXX, SpankBang). These are much bigger than any niche site, and the
   existing `xhamster` plugin is already the template for this pattern.
2. **New-site IEs where the generic extractor is weak or absent.** Best
   traffic/effort candidates: **PornHat**, **Porn300**, **Aznude**, **HQPorner**,
   then **Porntrex / Xozilla / SexVid** via a shared KVS base.

If you only build one thing, build the **shared KVS base** and use it to replace
the duplicated `_KvsTubeIE` in `01tube` and `fuxxx`. It covers the largest number
of future sites per line of code.

## Track 1: local overrides (highest traffic impact)

These are not new sites. They are xhamster-style local extractors that take over
from a built-in extractor that returns no formats or a 403 in some environments.

| Site | Approx. traffic | What happens with stock yt-dlp now | Why an override is worth it |
| --- | --- | --- | --- |
| **XVideos** | ~2.6B/mo | Current video page: `No video formats found!`. The page now boots an `HTML5Player`/HLS path instead of the old `setVideoUrl*` keys. | #2 adult site. A local extractor can read the current player payload or mobile page, same approach as the xhamster plugin. |
| **XNXX** | ~1.16B/mo | Current page: `No video formats found!`. Same player family as XVideos. | #4 adult site, and this repo already has a XNXX Stash scraper, so the metadata side is done. |
| **SpankBang** | ~500M/mo | Homepage and video pages return `403 Forbidden` to plain HTTP clients. | Needs the same impersonation/fallback treatment as xhamster. High traffic, and the fix is well understood. |
| **PornHub** | ~4B/mo | Generally works upstream, but is geo/age-gated in many networks. | Only build an override if it actually fails from the deployment's egress; otherwise leave it. |

Suggested order: **XVideos → SpankBang → XNXX**. Verify each against 3–5 current
URLs before committing; the failures above may be IP- or environment-dependent.

## Track 2: new-site IEs

Ranked by (traffic × missing support × effort). "Generic" means what stock
yt-dlp does today with no site extractor.

| Site | Approx. traffic | Generic today | Stash scraper? | Player tech | Effort | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| **PornHat** | ~115M/mo, growing fast | Works via `html5`, but titles get ` (1)` suffixes and formats are messy | No | Direct `<source src=".../get_file/...mp4">` | Low (2–4h) | **Build** |
| **Porn300** | Large (tier B) | Works via `html5`, but `format_id` is `0` and title includes the site suffix | No | Direct `<source>` on `cdnst*.servitubes.com` | Low (2–4h) | **Build** |
| **Aznude** | ~117M/mo | `generic` exposes each quality (lo/hi/hd) as a separate "video" | No | Direct CDN mp4 variants | Low (2–3h) | **Build** |
| **HQPorner** | ~102M/mo | `Unsupported URL` | Yes (`HQPorner`) | Embeds `//mydaddy.cc/video/<id>/`; follow the partner player | Medium (0.5–1d) | **Build** |
| **Porntrex** | Large (tier B) | Works via `generic`, but no uploader/date/thumbnail in the info dict | No | Classic KVS `flashvars` (`video_url`, `video_alt_url`) | Low–med (with KVS base) | **Build via KVS base** |
| **Xozilla** | Large (tier B) | Works via `generic` (720p) | No | Classic KVS `flashvars` | Low–med (with KVS base) | **Build via KVS base** |
| **SexVid** | Mid (tier B) | Fails: `Unable to extract flashvars … JSONDecodeError` because of JS interpolation inside the flashvars block | No | Classic KVS `flashvars`; shares CDN with `rat.xxx`, `pornid.xxx`, `hdtube.porn`, `zbporn.com` | Low–med (with KVS base) | **Build via KVS base** |
| **DefineBabe** | Mid (tier B) | `Unsupported URL` | No | `Playerjs` + `/player/get_video.php?q=720p` | Medium (0.5–1d) | Next |
| **PornOne** | Mid (tier B) | `Unsupported URL` | No | Video.js behind an age gate; URLs are not in the static HTML | Medium–high (1d) | Next |
| **PimpBunny** | ~119M/mo | `Unsupported URL` | Yes (`PimpBunny`) | KVS, but behind a BunnyShield JS challenge | High (1–2d, brittle) | Only if the challenge is solvable |
| **MissAV** | ~157M/mo | No upstream IE | Yes (`MissAV (en)`) | JAV aggregator | High | Skip: copyright/piracy-heavy |
| **Faphouse** | ~105M/mo | No upstream IE | Yes (`Faphouse`) | Tokenised/paywalled streaming | High | Skip: paywall |
| **Tktube** | ~106M/mo | No upstream IE | No | Unknown | Unknown | Skip for now: `tktube.com` did not resolve during research |
| **Qorno** | ~105–138M/mo | `Unsupported URL` (`myapi.agego.com/noJS`) | No | JS SPA + AgeGo | High | Defer |
| **Erome** | ~337M/mo | No upstream IE | No | Image/GIF albums, not a video player | Different | Not an IE; different extractor type |
| **PornDoe** | Mid (tier B) | n/a | No | Custom/HLS; returns 403 in some environments | High | Defer |
| **ManyVids / ThisVid / Clips4Sale** | Various | Already supported upstream (or Stash-only for Clips4Sale) | Yes | — | — | No IE needed |
| **Motherless** | Large | Deliberately unsupported upstream (`KnownLiabilityIE`) | No | — | — | Not worth fighting upstream policy |

Traffic tiers: A ≈ 100M+/mo, B ≈ 20–100M/mo (rough). "Mid" means the site is
well known but outside the top-25 snapshots used here.

## The shared KVS base

`01tube` and `fuxxx` currently carry byte-identical copies of `_KvsTubeIE`. The
same base, extended with two more modes, would cover most of the new candidates:

1. **JSON API mode** — `/api/json/video/...` + `/api/videofile.php`, used by
   `01tube` and `fuxxx`.
2. **Classic flashvars mode** — parse `flashvars = { video_url, video_alt_url,
   video_title, ... }`; used by `Porntrex`, `Xozilla`, `SexVid`, and many other
   KVS tubes.
3. **HTML5 sources mode** — parse `<source src>` tags; used by `PornHat` and
   `Porn300` (though those are simple enough to do standalone).

Suggested shape:

```text
yt_dlp_plugins/
  extractor/
    _kvs.py          # shared base + helpers
    onetube.py       # OneTubeIE(_KvsTubeIE)
    fuxxx.py
    porntrex.py
    xozilla.py
    sexvid.py
    pornhat.py
    porn300.py
```

Each site class should be mostly `_SITE`, `_VALID_URL`, and tests. That is the
same pattern as the current two plugins, just not duplicated.

One packaging caveat: each folder has its own `yt_dlp_plugins` package, so a
shared `_kvs.py` cannot be imported across site folders while the repository
keeps them separate. The installers therefore merge every package's
`yt_dlp_plugins/` tree into a single `xscrape` plugin package
(`<plugin root>/xscrape/yt_dlp_plugins`) before copying it into a yt-dlp plugin
directory. That merged package is where a shared base belongs:

- move `_kvs.py` into the shared tree (one copy in the bundle), or
- keep it in one package and have the installer include it, or
- accept one vendored `_kvs.py` per package.

The combined package is cleaner and makes the "add a KVS site" change a
one-file diff.

## Quick wins: mirrors of sites already handled

These do not need new IEs, just wider URL patterns / manifests:

- **XHamster**: `xhaccess.com` is an xhamster mirror and is not in the upstream
  `_DOMAINS` regex or the local plugin. `xhamster2.com`, `xhamster18.desi`,
  `xhamster46.desi` already match `xhamster\d+\.(?:com|desi)`.
- **XVideos**: `xvideos.es` and `xvideos2.com` are already in the upstream
  `XVideosIE` regex.
- **XNXX**: upstream only covers `xnxx.com` / `xnxx3.com`; `xnxx.es` and
  `xnxx.gold` are not covered. Extend the local pattern if you use those mirrors.
- **PornHub network**: `tube8.com`, `redtube.com`, `youporn.com` are already
  upstream; no need for local IEs.

## Recommendation

If the goal is maximum useful coverage for the least code:

1. **Build the shared KVS base** and port `01tube`/`fuxxx` to it.
2. **Add SexVid** first (generic is actually broken), then **Porntrex** and
   **Xozilla** (generic works, but the IE gives clean metadata).
3. **Add Porn300 and PornHat** (both are direct `<source>` parses, missing Stash
   coverage, high traffic).
4. **Add Aznude** (simple, and fixes the generic extractor's one-entry-per-quality
   bug).
5. **Add HQPorner** (Stash scraper already exists, so only the IE is missing).
6. **Then evaluate XVideos / SpankBang / XNXX overrides** with current URLs; if
   stock yt-dlp is failing in your environment, these are the highest-traffic
   wins by far.

## Implemented

Quick wins:

- `xhamster`: added `xhaccess.com` to the yt-dlp override (including a sibling
  `XHamsterMirrorIE`, because a plugin override only runs after the bundled
  regex matches), the Stash scraper host validation, scene/performer URL lists,
  tests and manifest.
- `xnxx`: added `xnxx.es` / `xnxx.gold` to the Stash scraper URL lists and
  manifest. The yt-dlp side is covered by `XNXXEmbedIE`.
- `xvideos.es` / `xvideos2.com` were already covered by the bundled regex and
  the new override.

Local overrides:

| Folder | Class | Live result |
| --- | --- | --- |
| `xvideos/` | `XVideosIE` | Works via `/html5player/getvideo/...` |
| `xnxx/yt_dlp_plugins/` | `XNXXIE`, `XNXXEmbedIE` | Works via the same player endpoint; mirrors covered |
| `spankbang/` | `SpankBangIE`, `SpankBangMirrorIE` | Works with `curl_cffi` impersonation |

New sites:

| Folder | Class(es) | Live result |
| --- | --- | --- |
| `pornhat/` | `PornHatIE` | HLS master (360p/480p/720p), clean metadata |
| `porn300/` | `Porn300IE` | direct MP4, clean metadata |
| `aznude/` | `AznudeIE` | one video with lo/hi/hd formats |
| `hqporner/` | `HQPornerIE` | follows the partner player iframe |
| `definebabe/` | `DefineBabeIE` | Playerjs `get_video.php` formats |
| `pornone/` | `PornOneIE` | formats from the public embed page |
| `_xscrape_kvs/` | `PorntrexIE`, `XozillaIE`, `SexVidIE` | shared flashvars parser; SexVid's JS-interpolated block works |
| `someporn/` | `SomePornIE` | JSON-LD metadata and the watch page's HLS `<source>` |
| `zenporn/` | `ZenPornIE` | partner-player API, homoglyph base64 file URLs, scene/performer metadata |
| `privatehomeclips/` | `PrivateHomeClipsIE` | KVS JSON API for scenes and search (client-rendered shell) |
| `bigvideo/` | `BigVideoIE` | resolves the original tube URL and delegates to its extractor |
| `adulttime/` | `BurningAngelIE`, `Sextury21IE` | Gamma/Adult Time Algolia metadata; free public trailers |
| `_xscrape_kvs/` | `PornGemIE` | classic KVS flashvars; canonical `/videos/<slug>-<id>/` URLs |
| `pornone/` | `PornOneIE` | canonical `/category/slug/id/` URLs; 480p + 1080p player sources |
| `txxx/` | `TxxxIE` | KVS JSON API for txxx.com and txxx.tube scenes/search |
| `reptyle/` | `ReptyleIE` | TeamSkeet/Reptyle/Gamma network JSON-LD; public HLS trailer via the stream endpoint |
| `nuvid/` | `NuvidIE` | player config JSON; direct MP4 qualities on desktop and mobile URLs |
| `teentuber/` | `TeenTuberIE` | schema.org JSON-LD direct MP4; data-attribute search cards |

Tests: the full repository suite is green.

Live verification:

```bash
yt-dlp --plugin-dirs . -F '<url>'
```

`spankbang` needs `curl_cffi` (`pip install curl_cffi`); without it the plugin
raises a clear error instead of a bare 403. It is installed in the environment
used for development.

Every package now has both a Stash scraper and a yt-dlp extractor:
HQPorner, Porn300, PornHat, PornOne, DefineBabe, Aznude, SpankBang, XVideos,
the KVS trio (Porntrex, Xozilla, SexVid), PornFlip, PimpBunny, PornMegaload,
VIP4K, PornDoe, Ixxx, Qorno, and Some.Porn. Each has a manifest and offline
tests.

Not built:
- Tktube — the original domain is NXDOMAIN and the surviving domains are
  parked, ad-redirecting, or unofficial clones.
- Erome — image/GIF galleries, not video; excluded by request.
- FapHouse — paywalled/DRM.
- MissAV — piracy-heavy; skipped.

SpankBang and PornDoe use direct egress in some environments because a shared
proxy is Cloudflare-blocked; PimpBunny needs the proxy. Re-run the container
setup script after a Stash container update to restore `curl` and `curl_cffi`.

## Sources

- yt-dlp supported sites / extractor list: <https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md>
- yt-dlp KVS generic extractor history: <https://github.com/yt-dlp/yt-dlp/pull/2328>
- yt-dlp HQPorner policy discussion: <https://github.com/yt-dlp/yt-dlp/issues/7116>
- Traffic snapshots: <https://pornrider.com/blog/...> and <https://webtraffic.cc/category/adult-video-and-tubes>

# iXXX package

Stash metadata scraper and yt-dlp extractor for `ixxx.com`.

## Files

```text
ixxx/
  ixxx.yml                         # Stash scraper definition
  ixxx_scraper.py                  # Stash script scraper + standalone CLI
  manifest                         # Stash package manifest
  yt_dlp_plugins/extractor/ixxx.py # yt-dlp extractor plugin
  tests/                           # pytest tests and HTML fixtures
```

Do not copy the tests or `__pycache__` into the Stash scraper directory.  Copy
`ixxx.yml`, `ixxx_scraper.py` and `manifest` together, or point the script path
in the YAML at an absolute path.  For yt-dlp, install the extractor with
`./install.sh --no-stash` from the repository root.

## Stash actions

All eight actions use the standard `--stash <action>` stdin/stdout JSON
protocol:

| Action | What it does |
| --- | --- |
| `sceneByURL` | Parses a legacy iXXX scene page, or decodes an `/out/?l=...` source link and reads the source page. |
| `sceneByName` | Searches `https://www.ixxx.com/searching/?queryString=...` and returns scene cards. |
| `sceneByQueryFragment` | Uses the fragment URL when present, otherwise falls back to `sceneByFragment`. |
| `sceneByFragment` | Cleans the file name/title, searches iXXX, picks the closest match and scrapes its page. |
| `performerByURL` | Parses `/pornstar/<slug>`, `/pornstar-gay/<slug>` and `/pornstar-shemale/<slug>`. |
| `performerByName` | Uses the ungated grouped suggestion endpoint and returns performer URLs. |
| `performerByFragment` | Uses a fragment URL/name, or the file name, to find the performer page. |

The scene parser understands JSON-LD `VideoObject`/`Movie`, OpenGraph and
Twitter meta tags, `video:duration`, `<time datetime>`, `<video>`/`<source>`
tags, JavaScript player URLs, performer links (`/pornstar/`, `/models/`,
`/actors/`, `/actress/`, ...), category/tag links (`/c/`, `/tag/`) and
`/source/` studio links.  The card parser understands the current Tailwind
`card`, `item-link`, `item-title`, `item-image`, `item-source` and `badge`
markup.

The standalone CLI is available for debugging:

```bash
python3 ixxx_scraper.py performers angela
python3 ixxx_scraper.py performer https://www.ixxx.com/pornstar/<name>
python3 ixxx_scraper.py search "angela white"
python3 ixxx_scraper.py scene https://www.ixxx.com/video/<id>/<slug>
```

## yt-dlp extractor

`IxxxOutIE` matches `https://www.ixxx.com/out/?l=...`.  The payload contains
the original source URL; the plugin decodes it and returns a transparent
`url_result`, so yt-dlp uses the source site's own extractor (Xozilla, EPorner,
FapHouse, ...) or its generic fallback.  If the payload is itself an `.mp4`,
`.m3u8` or `.mpd` URL, the plugin builds formats directly.

`IxxxIE` matches legacy/self-hosted paths (`/video/`, `/videos/`, `/v/`,
`/watch/`, `/embed/`) and extracts direct MP4, HLS and DASH formats plus the
metadata above.  It uses `impersonate=True` (curl_cffi Chrome TLS) and reports
the age gate or a Cloudflare challenge explicitly.

## Age gate

The gate is not always active.  On 2026-12-08 the homepage, category pages and
`/out/?l=...` links returned normal HTML through the shared proxy, so outbound
scene metadata and the source-site yt-dlp handoff work without cookies.  The
gate can still appear for other egress IPs or when the site re-enables it.

When the gate *is* active it is server-side and cannot be bypassed with a
cookie or header.  This was verified live on 2026-12-02 UTC:

* `GET https://www.ixxx.com/` (and every category, search, performer, legacy
  scene and `/out/` path) returns `302 Location: /age-verification`.
* The redirect deletes the cookie:
  `Set-Cookie: ageVerification=deleted; Max-Age=0; path=/; secure; samesite=lax`.
* `/age-verification` is an AgeGO s2s page plus AgeVerif OAuth and Yoti
  options:

  ```html
  <script type="application/json" id="agego-config">
    {"asi":"c2802dad-b989-4a88-996d-c0c90c250a6e", ...}
  </script>
  <form action="/age-verification/connect/agego" method="POST">
  <form action="/age-verification/connect/ageverif" method="POST">
  <form action="/age-verification/connect/yoti" method="POST">
  ```

* The server checks the provider result, not a client-side flag.  These were
  tried and all still returned `302 /age-verification`:
  `ageVerification=` (empty, `1`, `true`, `deleted`, a date),
  `agego_aver`, `discl`, `noagvf`, `abn_age_verified`, `age_verified`,
  `ageVerified`, `over18`, `over_18`, `adult`, `avs_verified`, `ageverif`.
  Googlebot/Bingbot user agents, `X-Forwarded-For`, `X-Real-IP`,
  `CF-IPCountry`, `Referer: https://www.google.com/`, and locale prefixes also
  did not help.  The `ta` cookie is a tracking/consent payload
  (`6;["",0,0,0,"2026-12-02",null,false,false]|...`), not an unlock.
* The AgeGO `agego_aver` cookie is set client-side after the provider callback;
  AgeVerif's older `discl`/`noagvf` bypass was removed from production.  Faking
  the provider callback would be an age-verification bypass, so this package
  does not do that.

A verified browser session still works.  Export the cookie header and pass it:

```bash
export IXXX_COOKIE='ageVerification=...; other=...'
export IXXX_PROXY='socks5://user:pass@host:1080'   # optional
python3 ixxx_scraper.py performer \
  https://www.ixxx.com/pornstar/<name>
```

The exported header is imported into the shared persistent cookie jar (see
[docs/COOKIES.md](https://github.com/xeanalyth/xscrape/blob/main/docs/COOKIES.md)), so it survives the per-scrape process exit and
is reused until `XSCRAPE_COOKIE_TTL_DAYS` elapses or a new value is exported.

`IXXX_PROXY` (or `--proxy`) is normalised to `socks5h://` / `socks4a://` so
remote DNS works inside the Stash container.  `curl_cffi` supplies Chrome
impersonation; a `curl` subprocess is the fallback for SOCKS when `curl_cffi`
is missing from that interpreter.

## Live verification

* On 2026-12-08, with the gate inactive, a category page and its `/out/?l=...`
  links returned HTTP 200 and the Stash `sceneByURL` action parsed the decoded
  source page (title, image, performers and studio).  Legacy `/video/<id>`
  URLs now return HTTP 404, so the live target is an `/out/` link.
* `performers angela` works without verification because
  `/search-term/suggest-grouped/...` is not gated.  It returned Angela White,
  Angel Young and Angel Wicky with `/pornstar/<slug>` URLs.
* On 2026-12-02, `performer`, `search` and legacy `scene` requests returned the
  age gate error above, as expected.
* The yt-dlp plugin was loaded from the standard yt-dlp plugin directory.  On
  2026-12-08, an outbound link resolved through the plugin to an
  FapHouse/FHChannel source (`fhgte.com` redirect) and produced title, duration
  and formats.  On
  2026-12-02 the same outbound decode proved the plugin was what performed the
  work: with `YTDLP_NO_PLUGINS=1` the URL still failed at
  `https://myapi.agego.com/noJS`.
* The current site structure used by the parsers was checked against Internet
  Archive captures of the live server-rendered pages (2026-05/2026-10): the
  homepage/category/performer card markup, the `/out/?l=` payload, the
  performer heading and related-category lists, and the 120-card search pages.
  The 2026 site is an aggregator and exposes no self-hosted scene page; scene
  cards link out to source sites.  No live media was downloaded.

## Tests

```bash
python3 -m pytest ixxx/tests -q
```

The tests cover URL decoding, card/scene/performer parsing, all Stash actions
with mocked HTTP, age-gate and Cloudflare detection, SOCKS normalisation and
the curl fallback, plus yt-dlp suitable URLs, HLS/direct format extraction,
outbound delegation and error paths.

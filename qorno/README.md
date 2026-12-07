# Qorno package

Stash script scraper and yt-dlp redirect extractor for **qorno.com**.

## What Qorno actually is

Qorno is an aggregator, not a video host. Every scene card points at

```
https://www.qorno.com/out/?l=<base64 payload>
```

which returns HTTP 302 (plus a meta-refresh body) to a partner site such as
Around.xxx, BigBigTits/FapNFuck, Eporner, Interracial.com or an XHamster
partner. There is no Qorno-owned `/video/<id>` page. Performer pages
(`/pornstar/<slug>`) and collection/search pages (`/category/<slug>`,
`/search/<term>`) are server-rendered and scrapeable.

## Age verification

From Australia (the development host) every content request returns:

```
HTTP 302  Location: https://www.qorno.com/age-verification
```

The gate page contains a `<dialog id="age-verification">` with forms for
AgeGO, AgeVerif and Yoti. It is enforced server-side:

* No cookie or HTTP header unlocks it. Forging an `ageVerification` cookie
  only produces the gate again.
* `myapi.agego.com/noJS` is only the `<noscript>` fallback of the age vendor.
* The same pages are served without the gate from other regions. This was
  verified by fetching live pages through a foreign-egress reader.

The scraper detects the gate and raises a clear error. If Stash runs in a
gated region, set `QORNO_PROXY` (or `--proxy`) to an HTTP/SOCKS proxy in a
region where Qorno serves content. Use this only where such access is lawful.
The code does not forge age-verification cookies.

## Features

* `sceneByURL`: follows a Qorno `/out/` redirect and reads the partner page's
  schema.org `VideoObject` / OpenGraph / meta metadata. It returns the Qorno
  `/out/` URL as the scene URL so re-scraping stays on Qorno.
* `sceneByName` / `sceneByQueryFragment` / `sceneByFragment`: searches Qorno
  and parses scene cards (title, thumbnail, duration, source studio,
  performer labels, relative date). Scene URLs are the Qorno `/out/` links.
* `performerByURL` / `performerByName` / `performerByFragment`: parses
  `/pornstar/<slug>` pages. Qorno currently publishes only the performer name
  (no bio, photo, aliases or measurements), so only the name and URL are
  returned.
* yt-dlp plugin: decodes the `/out/` payload and returns a `url_result` so
  yt-dlp can delegate the partner page to its own extractor. Qorno hosts no
  media, so the plugin never downloads or guesses media URLs.

## Layout

```
qorno/
├── qorno.yml
├── qorno_scraper.py
├── manifest
├── yt_dlp_plugins/extractor/qorno.py
└── tests/
    ├── fixtures/          # real HTML captured 2026-12-03
    ├── test_qorno_stash.py
    └── test_qorno_ytdlp.py
```

## Requirements

* Python 3.9+
* `curl_cffi` in the Python that Stash uses (`pip install curl_cffi`)
* `yt-dlp` for the optional extractor

The script also falls back to `urllib` when curl_cffi is absent, but Qorno is
behind Cloudflare and will usually challenge a plain request. With a SOCKS
proxy, curl_cffi is required (`socks5://` is normalized to `socks5h://` so DNS
is resolved remotely).

## CLI

```bash
python3 qorno_scraper.py search "brandi love"
python3 qorno_scraper.py performer https://www.qorno.com/pornstar/brandi-love
python3 qorno_scraper.py scene 'https://www.qorno.com/out/?l=...'
```

Stash mode reads one JSON fragment from stdin and writes one JSON fragment (or
array) to stdout:

```bash
echo '{"url":"https://www.qorno.com/out/?l=..."}' \
  | python3 qorno_scraper.py --stash sceneByURL
```

## Tests

```bash
python3 -m pytest qorno/tests -q
```

The fixtures are real Qorno/target markup (captured 2026-12-03), trimmed to
the relevant cards/head sections. No live network is used by the test suite.

## Live verification (2026-12-03 local / 2026-12-02 UTC)

* Direct fetch from the Australian host → `AgeVerificationError` (expected).
* Live `/search/interracial` and `/pornstar/brandi-love` HTML fetched through a
  foreign-egress reader → 120 cards each, parsed correctly.
* Live BigBigTits `/out/` redirect → title, description, date, image, duration,
  studio and tags parsed correctly.
* Live Around.xxx `/out/` redirect → title, studio, performers and tags parsed;
  that partner page exposes no reliable date, image or duration.
* Stash `--stash sceneByURL` subprocess returned valid JSON.

## Limitations

* Qorno has no scene page, so `sceneByURL` must follow the redirect to a
  partner. Metadata quality depends on the partner page: JSON-LD-rich partners
  yield the full set; JS-only partners may yield only title/studio/tags.
* Qorno card dates are relative ("5 days ago"). They are converted to an
  approximate ISO date using the current UTC time.
* Card listings have no tags; tags come from the partner page for
  `sceneByURL`.
* Performer pages have no bio/image; only name and URL are available.
* Age-gated regions need a proxy (see above).

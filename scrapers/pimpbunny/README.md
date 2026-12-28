# PimpBunny package

Stash script scraper and yt-dlp extractor for `pimpbunny.com`.

## Files

- `pimpbunny.yml` / `pimpbunny_scraper.py` — Stash script scraper.
- `manifest` — Stash package metadata. `version` is a compact UTC timestamp
  (`YYYYMMDD.HHMMSS`) matching `date`; `content_hash` is the SHA-256 of
  `pimpbunny.yml` + `pimpbunny_scraper.py`.
- `yt_dlp_plugins/extractor/pimpbunny.py` — yt-dlp extractor plugin.
- `tests/` — offline tests using recovered live HTML fixtures.

## Stash

Copy `pimpbunny.yml` and `pimpbunny_scraper.py` into the Stash scrapers
directory, then reload scrapers. The script supports:

- Scenes: `sceneByURL`, `sceneByName`, `sceneByFragment`,
  `sceneByQueryFragment`
- Performers: `performerByURL`, `performerByName`, `performerByFragment`

Extracted scene fields: title, details (when the page provides one), date,
image, canonical URL, studio (`PimpBunny`), performers with URLs, categories +
tags, and duration. Performer fields: name, canonical/showcase URLs, social
profile URLs, image, biography, and top-list tags.

PimpBunny's screenshot CDN returns 403 to plain HTTP clients, so the scraper
fetches scene and performer images with `curl_cffi` TLS impersonation and
returns a `data:` URI. Scene-list results omit images; the selected result is
re-fetched with its full image.

The Stash container needs `curl_cffi` (the host and the `stash` container in
this environment already have it) and a working proxy. The script checks
`PIMPBUNNY_PROXY`, then the standard `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY`
variables; `socks5://` is rewritten to `socks5h://`. If `curl_cffi` is
unavailable, a `curl` CLI fallback handles SOCKS proxies.

## yt-dlp

Install the extractor with the repository installer:

```sh
./install.sh --no-stash
```

The extractor reads the KVS flashvars object and JSON-LD. It exposes every
progressive MP4 rendition (360p through 1440p when present) and sets title,
description when available, upload date, duration, thumbnail, model/uploader,
categories, tags, and age limit.

For a run with a site-specific proxy:

```sh
PIMPBUNNY_PROXY='socks5h://user:pass@host:1080' \
  yt-dlp --skip-download --print '%(title)s' \
  'https://pimpbunny.com/videos/<slug>/'
```

## BunnyShield

A direct datacenter request is usually answered with a 403 BunnyShield
proof-of-work page (`Establishing a secure connection ...`, `data-pow`,
`shield-challenge.js`). With the configured SOCKS proxy and `curl_cffi`
Chrome impersonation, live pages usually return 200 without solving the
challenge. When the direct route is still challenged or returns an edge
403/404, the script retries once through the configured FlareSolverr/Byparr
solver (`PIMPBUNNY_FLARESOLVERR_URL` or `FLARESOLVERR_URL`, with
`PIMPBUNNY_FLARESOLVERR_TIMEOUT_MS` defaulting to 25 s). If no solver clears
it, the scraper raises an explicit error explaining how to configure
`curl_cffi`, the proxy and the solver.

## Tests

```sh
python3 -m pytest pimpbunny/tests -q
```

# PornoXO extractor

yt-dlp extractor package for **pornoxo.com** (PornoXO) video and embed pages.

## Files

| File | Purpose |
| --- | --- |
| `yt_dlp_plugins/extractor/pornoxo.py` | yt-dlp plugin (`PornoXOIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline page fixtures and extractor tests. |

The package ships an extractor only; it declares no Stash scraper actions.

## yt-dlp

`PornoXOIE` handles scene URLs such as
`https://www.pornoxo.com/videos/<id>/<slug>/` (with or without `www`, a
trailing `.html`, query strings or fragments) and embed URLs such as
`https://www.pornoxo.com/embed/<id>/<token>/<width>/<height>/`.

The page's player configuration is a JavaScript `sources` object. Current
pages expose an adaptive HLS source under `hlsAuto`; the URL resolves to a
master playlist whose variants are expanded into HLS formats. Older/alternate
player payloads with `hls` or `mp4` source lists are also handled. Scene pages
provide schema.org `VideoObject` JSON-LD with the title, thumbnail, upload
date, tags and duration; embed pages provide the title, poster, duration and
sources from the player configuration. The extractor returns the id, slug,
title, description when it adds information beyond the title/tags, duration,
upload date, thumbnail, tags, uploader, view count, `age_limit` 18 and the
extracted formats.

PornoXO age-verifies visitors from some regions (including Australia) and its
proxy-facing edge may present a Cloudflare challenge. When the page is
age-gated or challenged, the extractor retries through the configured
FlareSolverr/Byparr API, forwarding yt-dlp's proxy so the solver can use a
remote egress. Point `PORNOXO_FLARESOLVERR_URL` (or `FLARESOLVERR_URL`) at the
solver endpoint and use `--proxy`/the standard proxy variables as usual. A
verified browser session can instead be supplied with `--cookies`.

```sh
yt-dlp --simulate 'https://www.pornoxo.com/videos/<id>/<slug>/'
```

## Tests

```sh
python3 -m pytest tests/
```

The tests use saved page fixtures and make no network requests.

# ManyVids package

Stash scrapers for `manyvids.com` scenes, posts and performers.

## Contents

| Path | Purpose |
| --- | --- |
| `manyvids.yml` | Stash script scraper definition. |
| `manyvids_scraper.py` | Scene/performer API parsing and fragment search. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/manyvids.py` | Vendored `ManyVidsIE` (yt-dlp 2026.12.08 snapshot). |
| `tests/` | Manifest, parser and search-shape tests. |

## Why this local scraper exists

The previous `ManyVids.yml` returns an image URL for every search result.
Stash eagerly downloads thumbnails for the whole result list, and ManyVids
serves them from several CDNs. With a long result list those downloads were
being cancelled and filled the log with:

```text
Could not set image using URL ...: context canceled
```

This package omits images from `sceneSearch`. The chosen result is fetched
again by `sceneByQueryFragment`, which supplies the full scene image. `sceneByURL` also handles legacy `/Post/<id>` URLs through the public
`api.manyvids.com/feed/posts/<id>` endpoint. All other actions (URL, filename,
performer search/URL) are unchanged.

## yt-dlp

`yt_dlp_plugins/extractor/manyvids.py` is a vendored copy of the official
`ManyVidsIE` from yt-dlp 2026.12.08. It uses the public BFF store API. Paid or
subscription-only videos return a preview format with a warning, matching
upstream; purchase cookies are needed for the full file.

## Proxy

`manyvids_scraper.py` honours `MANYVIDS_PROXY`, then the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case). SOCKS
proxies are routed through `curl`. No proxy URL is hard-coded.

## Tests

The tests are offline and check the search scraper no longer declares images
and that the manifest hash matches the package files.

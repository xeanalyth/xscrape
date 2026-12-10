# ManyVids package

Stash scrapers for `manyvids.com` scenes and performers.

## Contents

| Path | Purpose |
| --- | --- |
| `manyvids.yml` | Stash scraper definition. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/manyvids.py` | Vendored `ManyVidsIE` (yt-dlp 2026.12.08 snapshot). |
| `tests/` | Manifest and search-shape tests. |

## Why this local scraper exists

The previous `ManyVids.yml` returns an image URL for every search result.
Stash eagerly downloads thumbnails for the whole result list, and ManyVids
serves them from several CDNs. With a long result list those downloads were
being cancelled and filled the log with:

```text
Could not set image using URL ...: context canceled
```

This package omits images from `sceneSearch`. The chosen result is fetched
again by `sceneByQueryFragment`, which supplies the full scene image. All
other actions (URL, filename, performer search/URL) are unchanged.

## yt-dlp

`yt_dlp_plugins/extractor/manyvids.py` is a vendored copy of the official
`ManyVidsIE` from yt-dlp 2026.12.08. It uses the public BFF store API. Paid or
subscription-only videos return a preview format with a warning, matching
upstream; purchase cookies are needed for the full file.

## Proxy

`manyvids.yml` uses Stash's `scrapeJson` action, so requests go through
Stash's HTTP client and therefore the proxy configured in the Stash container
(`HTTPS_PROXY`/`HTTP_PROXY`). No proxy URL is hard-coded.

## Tests

The tests are offline and check the search scraper no longer declares images
and that the manifest hash matches the package files.

# GayXNow scraper

Stash metadata scraper for **gayxnow.com**.

## Files

| File | Purpose |
| --- | --- |
| `gayxnow.yml` | Stash script scraper definition. |
| `gayxnow_scraper.py` | Thin entry point into the shared KVS runtime. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser/fixture tests. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>/` pages.
- `sceneByName` — `/search/?q=<text>` results.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename search.
- `performerByURL` — `/pornstars/<slug>/` profile pages.
- `performerByName` — model index search at `/pornstars/`.
- `performerByFragment` — selected performer URL, or a name search.

Scene fields come from the page's KVS `flashvars` and OpenGraph metadata:
title, date, image, duration, categories, tags and cast. GayXNow is an
aggregator, so no studio is set. Performer pages provide name, image, bio,
origin, height, hair colour and measurements.

Scene pages do not always link every performer, and the site's own flashvars
leave `video_models` empty for those uploads. The cast is then empty rather
than guessed from the title.

## yt-dlp

The page exposes direct MP4 sources for multiple resolutions in flashvars, so
the shared KVS extractor handles it without a site-specific plugin.

## Proxy

The shared KVS runtime honours `KVS_PROXY`, then the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case). SOCKS
proxies are routed through `curl`.

## Tests

```sh
python3 -m pytest -q
```

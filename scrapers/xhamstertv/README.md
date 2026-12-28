# xHamster TV scraper

Stash metadata scraper and yt-dlp extractor for **xhamster.tv**. The site is a
server-rendered xHamster-branded tube that plays videos through `xh.video`
embeds, which resolve to the matching xHamster.com video.

No matching community scraper was found in the installed scraper tree, so this
package was added independently rather than adopted from an existing copy.

## Files

| File | Purpose |
| --- | --- |
| `xhamstertv.yml` | Stash script scraper definition. |
| `xhamstertv_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `yt_dlp_plugins/extractor/xhamstertv.py` | yt-dlp plugin (`XHamsterTvIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, Stash and yt-dlp plugin tests. |

## Stash actions

- `sceneByURL` — `/video/<slug>/`, including optional language and
  `gay`/`shemale` orientation prefixes.
- `sceneByName` — `/search/<slug>/` result cards.
- `sceneByQueryFragment` — selected scene URL or title lookup.
- `sceneByFragment` — downloader filename/title lookup.
- `performerByURL` — `/model/<slug>/` (orientation prefix preserved).
- `performerByName` — direct model slug lookup, falling back to the cast list
  of matching search results when no direct model page exists.
- `performerByFragment` — selected performer URL or name lookup.

Scene pages supply the title, canonical URL, published date, duration,
artwork, linked models and the combined category/tag list. Language-prefixed
URLs are normalised to the English page while preserving `gay`/`shemale`, so
tags stay in English. The site has no channel/studio field, and its meta
description is a generic SEO template, so neither studio nor details are
returned. Model pages supply the name and canonical profile URL; the site shows
no profile picture or biography on the model page. Title search returns the
site's own limited relevance list, so `sceneByName` passes those cards through
while `sceneByFragment`/`sceneByQueryFragment` only select a result whose title
matches the query.

## yt-dlp

`XHamsterTvIE` reads the player iframe on the xHamster TV scene page. For an
`xh.video/e/<token>` embed it follows the redirect to
`xhamster.com/embed/<id>` and delegates transparently to the bundled/local
xHamster extractor for `https://xhamster.com/videos/<id>`, so the xHamster
extractor handles the player cipher and formats.

```sh
yt-dlp 'https://xhamster.tv/video/<slug>/'
```

## Proxy

Proxy order: `XHAMSTERTV_PROXY` (or `XHAMSTER_TV_PROXY`), then
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper or lower case). `NO_PROXY` is
honoured for environment proxies. `curl` is used when available for proxy and
compression support.

## CLI

```bash
python3 xhamstertv_scraper.py scene 'https://xhamster.tv/video/<slug>/'
python3 xhamstertv_scraper.py search 'scene title'
python3 xhamstertv_scraper.py performer https://xhamster.tv/model/<slug>/
python3 xhamstertv_scraper.py performers 'Performer Name'
python3 xhamstertv_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest scrapers/xhamstertv/tests -q
```

# Subby Hubby scraper

Stash metadata scraper for **subbyhubby.com**.

## Files

| File | Purpose |
| --- | --- |
| `subbyhubby.yml` | Stash script scraper definition. |
| `subbyhubby_scraper.py` | Scene, search and performer parsing. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser/fixture tests. |

## Stash actions

- `sceneByURL` — `/tour/trailers/<slug>.html` and the matching
  `/tour/updates/<slug>.html` links from site search.
- `sceneByName` — `/tour/search.php?query=<text>` results, filtered to videos
  and mapped to their trailer pages.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename search.
- `performerByURL` — `/tour/models/<Name>.html` profile pages.
- `performerByName` — direct model slug first, then the paginated model index
  under `/tour/models/<page>/name/`.
- `performerByFragment` — selected performer URL, or a name search.

Scene fields come from the tour page: title, release date, thumbnail, runtime,
categories, featured models and a fixed `Subby Hubby` studio. Performer pages
provide the name and URL; an image is added when the name search resolves
through the model index.

## Media

The tour player links to the join page, so the free site exposes no
downloadable stream. This package is Stash-only and ships no yt-dlp extractor.

## Proxy

The script honours `SUBBYHUBBY_PROXY`, then the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case).
SOCKS proxies are routed through `curl`.

## Tests

```sh
python3 -m pytest -q
```

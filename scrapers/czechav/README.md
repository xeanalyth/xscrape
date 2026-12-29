# CzechAV scraper

Scene metadata for the CzechAV network of studio sites (Czech Casting, Czech Amateurs, Czech Streets, Czech Massage, Perverse Family and the other network domains). Metadata-only network package; public pages expose previews/trailers.

## Community check

Adopted from the community `CzechAV` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `czechav.yml` | Stash script scraper definition. |
| `czechav_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `sceneByName`
- `sceneByFragment`
- `sceneByQueryFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `CZECHAV_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/czechav/tests -q
```

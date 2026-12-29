# Little Caprice Dreams scraper

Scene and performer metadata for littlecaprice-dreams.com and its channels (POVdreams, ButtMuse, Caprice Divas, NASSTYx and others). Metadata-only network package; full videos require a membership.

## Community check

Adopted from the community `LittleCapriceDreams` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `littlecapricedreams.yml` | Stash script scraper definition. |
| `littlecapricedreams_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `sceneByName`
- `sceneByFragment`
- `sceneByQueryFragment`
- `performerByURL`
- `performerByName`
- `performerByFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `LITTLECAPRICEDREAMS_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/littlecapricedreams/tests -q
```

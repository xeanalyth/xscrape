# Family Therapy XXX scraper

Scene metadata for the Family Therapy XXX WordPress network (familytherapyxxx.com, analtherapyxxx.com, momcomesfirst.com and perfectgirlfriend.com). Metadata-only network package; free pages are trailers/previews.

## Community check

Adopted from the community `FamilyTherapyXXX` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `familytherapyxxx.yml` | Stash script scraper definition. |
| `familytherapyxxx_scraper.py` | Site entry point, parsers and Stash protocol. |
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

Honours `FAMILYTHERAPYXXX_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/familytherapyxxx/tests -q
```

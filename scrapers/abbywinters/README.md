# Abby Winters scraper

Scene metadata for abbywinters.com amateur shoots. Metadata-only studio package; full videos require a membership.

## Community check

Adopted from the community `AbbyWinters` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `abbywinters.yml` | Stash script scraper definition. |
| `abbywinters_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `sceneByFragment`
- `sceneByQueryFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `ABBYWINTERS_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/abbywinters/tests -q
```

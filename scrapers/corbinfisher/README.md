# Corbin Fisher scraper

Scene and performer metadata for Corbin Fisher, Bi College Fucks and Hot College Fucks public trailer/model pages. Metadata-only network package; full scenes require a membership.

## Community check

Adopted from the community `CorbinFisher` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `corbinfisher.yml` | Stash script scraper definition. |
| `corbinfisher_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `performerByURL`
- `sceneByFragment`
- `sceneByQueryFragment`
- `performerByFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `CORBINFISHER_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/corbinfisher/tests -q
```

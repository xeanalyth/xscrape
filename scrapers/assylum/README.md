# Assylum scraper

Scene metadata for assylum.com BDSM session pages. Metadata-only studio package; full scenes require a membership.

## Community check

Adopted from the community `Assylum` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `assylum.yml` | Stash script scraper definition. |
| `assylum_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `sceneByName`
- `sceneByFragment`
- `sceneByQueryFragment`

Search results return each scene card's thumbnail URL so Scrape Orchestrator
title-search candidates show artwork instead of blank thumbnails.

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `ASSYLUM_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/assylum/tests -q
```

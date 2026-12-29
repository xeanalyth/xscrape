# Nubiles scraper

Scene, gallery and performer metadata for the Nubiles network (nubilesporn.com, nubiles.net, nubilefilms.com and the network studio sites). Metadata-only network package; full scenes require a membership.

## Community check

Adopted from the community `Nubiles` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `nubiles.yml` | Stash script scraper definition. |
| `nubiles_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `galleryByURL`
- `performerByURL`
- `sceneByFragment`
- `sceneByQueryFragment`
- `performerByFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `NUBILES_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Access notes

The public network pages can answer automated requests with a Cloudflare
Turnstile challenge. The scraper detects the challenge and returns an empty
fragment; set `NUBILES_COOKIES` to a verified browser `Cookie` header to read
scene, gallery and performer pages. The three page templates in the community
scraper (Nubiles Porn, Nubile Films and standalone sites) are handled directly
in the script.

## Tests

```sh
python3 -m pytest scrapers/nubiles/tests -q
```

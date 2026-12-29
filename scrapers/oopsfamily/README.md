# Oops Family scraper

Scene, gallery and performer metadata for oopsfamily.com stepfamily scenes. Metadata-only studio package; the free site exposes previews/trailers.

## Community check

Adopted from the community `OopsFamily` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `oopsfamily.yml` | Stash script scraper definition. |
| `oopsfamily_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `galleryByURL`
- `sceneByName`
- `sceneByFragment`
- `sceneByQueryFragment`
- `performerByURL`
- `performerByName`
- `performerByFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `OOPSFAMILY_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/oopsfamily/tests -q
```

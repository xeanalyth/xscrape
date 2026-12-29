# Adult Empire scraper

Scene, movie group and performer metadata for adultempire.com and adultdvdempire.com VOD titles and clips. Metadata-only marketplace package; media availability depends on the customer account/trailer.

## Community check

Adopted from the community `AdultEmpire` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `adultempire.yml` | Stash script scraper definition. |
| `adultempire_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `sceneByName`
- `sceneByFragment`
- `sceneByQueryFragment`
- `groupByURL`
- `performerByURL`
- `performerByName`
- `performerByFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `ADULTEMPIRE_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Tests

```sh
python3 -m pytest scrapers/adultempire/tests -q
```

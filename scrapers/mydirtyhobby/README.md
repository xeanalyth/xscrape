# MyDirtyHobby scraper

Scene metadata for mydirtyhobby.com and mydirtyhobby.de amateur profiles and videos. Metadata-only marketplace package; full videos require a membership.

## Community check

Adopted from the community `MyDirtyHobby` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `mydirtyhobby.yml` | Stash script scraper definition. |
| `mydirtyhobby_scraper.py` | Site entry point, parsers and Stash protocol. |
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

Honours `MYDIRTYHOBBY_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Access notes

Requests send the `AGEGATEPASSED=1` cookie. Scene pages are parsed from the
current `profile_page` payload embedded in the HTML, and name search uses the
site's `/content/api/v2/global-search/all` POST endpoint.

## Tests

```sh
python3 -m pytest scrapers/mydirtyhobby/tests -q
```

# GayHDPorno scraper

Stash metadata scraper for **gayhdporno.com**.

## Files

| File | Purpose |
| --- | --- |
| `gayhdporno.yml` | Stash script scraper definition. |
| `gayhdporno_scraper.py` | Scene, search and fragment parsing. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser/fixture tests. |

## Stash actions

- `sceneByURL` — `/videos/<slug>-<encoded-id>.html` pages.
- `sceneByName` — `/se/?query=<text>` search results.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename search.

Scene fields come from the page's OpenGraph/Yandex metadata: title, date,
image, code, URL, duration, tags and a fixed `GayHDPorno` studio. The site has
no performer/profile pages, so no performer actions are provided.

## yt-dlp

The page exposes a direct MP4 `<source>`. yt-dlp's generic HTML5 extractor
resolves it without a custom plugin.

## Proxy

The script honours `GAYHDPORNO_PROXY`, then the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case).
SOCKS proxies are routed through `curl`. When the direct or proxy request gets
HTTP 403/429/503, the script retries through the configured FlareSolverr or
Byparr solver (`FLARESOLVERR_URL`, or `GAYHDPORNO_FLARESOLVERR_URL`) and
replays its clearance.

## Tests

```sh
python3 -m pytest -q
```

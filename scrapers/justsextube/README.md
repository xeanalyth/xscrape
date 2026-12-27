# JustSexTube scraper

Stash metadata scraper for **justsextube.com**.

## Files

| File | Purpose |
| --- | --- |
| `justsextube.yml` | Stash script scraper definition. |
| `justsextube_scraper.py` | Scene and search parsing. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/justsextube.py` | yt-dlp extractor for the free HLS stream. |
| `tests/` | Offline parser, wiring and extractor tests. |

## Stash actions

- `sceneByURL` — `/?video=<token>&c=<name>` scene pages, plus related `/c/?...` links that redirect to the canonical scene URL.
- `sceneByName` — `/?q=<text>` search results.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename search.

Scene pages provide the title, thumbnail, duration and tag list. The site has no performer pages, so no performer actions or performer metadata are offered.

Search results are noisy for long titles, so name and fragment lookups retry with shorter leading-word queries and keep the first result set containing a matching title.

## Media

Scene pages embed a free HLS master playlist. The package ships a yt-dlp extractor (`yt_dlp_plugins/extractor/justsextube.py`) that returns the title, thumbnail, duration, tags and fresh HLS formats; `install.sh` merges it into the shared `xscrape` plugin tree.

## Proxy and Cloudflare

The script honours `JUSTSEXTUBE_PROXY`, then the standard `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case). It uses `curl_cffi` browser impersonation when available and retries a challenged proxied request directly with the same fingerprint. A solver (FlareSolverr by default, or Byparr with `USE_SOLVER=byparr`) is the last resort; it reuses a named session (`JUSTSEXTUBE_FLARESOLVERR_SESSION`, default `justsextube`); see [the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/SOLVERS.md).

## Tests

```sh
python3 -m pytest -q
```

# WorldPHQ scraper

Stash metadata scraper for **worldphq.com**.

## Files

| File | Purpose |
| --- | --- |
| `worldphq.yml` | Stash script scraper definition. |
| `worldphq_scraper.py` | Scene and search parsing. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser/fixture tests. |

## Stash actions

- `sceneByURL` — `/?video=<id>&category=<name>` scene pages.
- `sceneByName` — `/?k=<text>` search results.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename search.

Scene pages provide the title, thumbnail and tag list. The site labels its
scenes with the source site's title (for example a JAV release), so the scraper
keeps the page title as-is. There are no performer pages and the model hook is
empty, so no performer actions or performer metadata are offered.

Search returns far too many results for a long title, so the scraper retries
with shorter leading-word queries and keeps the first result set that contains
a matching title. This also makes fragment lookups resolve to the right scene.

## Media

The scene page embeds a free HLS stream. The package ships a yt-dlp extractor
(`yt_dlp_plugins/extractor/worldphq.py`) that reads the master playlist and
returns a single scene entry with fresh HLS formats; `install.sh` merges it
into the shared `xscrape` plugin tree. The site sits behind a Cloudflare
managed challenge that rejects the configured proxy's browser fingerprint, so
the extractor requests the page with browser impersonation and falls back to a
direct `curl_cffi` request when the proxy egress is challenged. Media downloads
keep the downloader's normal proxy settings.

## Proxy and Cloudflare

The script honours `WORLDPHQ_PROXY`, then the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case). It uses
`curl_cffi` browser impersonation, which is the reliable way through this
site's Cloudflare challenge. The configured proxy is tried first; if Cloudflare
challenges that egress, the request is repeated directly with the same
fingerprint. A solver (FlareSolverr by default, or Byparr with
`USE_SOLVER=byparr`) is the last resort; in FlareSolverr mode it reuses a named
session (`WORLDPHQ_FLARESOLVERR_SESSION`, default `worldphq`); see
[the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md)).

## Tests

```sh
python3 -m pytest -q
```

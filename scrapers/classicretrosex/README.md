# Classic Retro Sex scraper

Stash metadata scraper and yt-dlp extractor for **classicretrosex.com**, a
free tube aggregator running a custom "phono" theme.

## Files

| File | Purpose |
| --- | --- |
| `classicretrosex.yml` | Stash script scraper definition. |
| `classicretrosex_scraper.py` | Scene and search parsing. |
| `yt_dlp_plugins/extractor/classicretrosex.py` | yt-dlp extractor for the free HLS stream. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and extractor tests. |

## Stash actions

- `sceneByURL` — `/?v=<token>&cat=<name>` scene pages and `/c/?...` related
  links, which redirect to the canonical scene URL.
- `sceneByName` — `/?search=<text>` search results.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename search.

Scene pages provide the title, thumbnail, duration and tag list. The site
labels its scenes with the source release's title, so the scraper keeps the
page title as-is. There are no performer pages and the model hook is empty, so
no performer actions are offered.

Search result cards carry only a thumbnail, duration and scene URL. The scraper
hydrates the leading cards from their scene pages until it finds the exact
title or reaches a small request budget, and retries with shorter leading-word
queries when the site's noisy search omits the target. The site's search is
best-effort: a full title can return a short catch-all listing that does not
include the scene, so URL and fragment lookups are the reliable paths.

## Media

Scene pages embed a free HLS master playlist. The package ships a yt-dlp
extractor that reads the page title, thumbnail, tags and master playlist, and
returns fresh HLS formats. `install.sh` merges it into the shared `xscrape`
plugin tree.

## Proxy and Cloudflare

The script honours `CLASSICRETROSEX_PROXY`, then the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case). The
site sits behind a Cloudflare managed challenge that rejects the configured
proxy's browser fingerprint, so the scraper uses `curl_cffi` browser
impersonation and repeats a challenged proxied request directly. A solver
(FlareSolverr by default, or Byparr with `USE_SOLVER=byparr`) is the last
resort; in FlareSolverr mode it reuses a named session
(`CLASSICRETROSEX_FLARESOLVERR_SESSION`, default `classicretrosex`); see
[the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md).
Media downloads keep the downloader's normal proxy settings.

## Tests

```sh
python3 -m pytest -q
```

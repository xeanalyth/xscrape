# PornoTubeguru scraper

Stash metadata scraper and yt-dlp extractor for **pornotubeguru.com**, a
free tube aggregator running a custom "phono" theme.

## Files

| File | Purpose |
| --- | --- |
| `pornotubeguru.yml` | Stash script scraper definition. |
| `pornotubeguru_scraper.py` | Scene and search parsing. |
| `yt_dlp_plugins/extractor/pornotubeguru.py` | yt-dlp extractor for the free HLS stream. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and extractor tests. |

## Stash actions

- `sceneByURL` — `/?v=<token>&c=<name>` scene pages and `/c/?...` related
  links, which redirect to the canonical scene URL.
- `sceneByName` — `/?search=<text>` search results.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename search.

Scene pages provide the title, thumbnail, duration and tag list. The visible
`<h1>` carries the title and the `div.riq` block lists the scene tags; the
category from `c=<name>` is included as a tag. There are no performer pages
and the model hook is empty, so no performer actions are offered.

Search result cards carry a title, thumbnail, duration and scene URL. Search is
noisy for long titles, so name and fragment lookups retry with shorter leading
word queries when the first result set does not contain the target.

## Media

Scene pages embed a free HLS master playlist. The package ships a yt-dlp
extractor that reads the page title, thumbnail, tags and master playlist, and
returns fresh HLS formats. `install.sh` merges it into the shared `xscrape`
plugin tree.

## Proxy and Cloudflare

The script honours `PORNOTUBEGURU_PROXY`, then the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case). The
site sits behind a Cloudflare managed challenge, so the scraper tries
browser-impersonated requests first and falls back to a solver (FlareSolverr
by default, or Byparr with `USE_SOLVER=byparr`). In FlareSolverr mode it
reuses a named session (`PORNOTUBEGURU_FLARESOLVERR_SESSION`, default
`pornotubeguru`); see
[the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/SOLVERS.md).
The yt-dlp extractor also falls back to the configured solver for challenged
page requests, while media downloads keep the downloader's normal proxy
settings.

## Tests

```sh
python3 -m pytest -q
```

# CrazyPorn (KVS)

Stash script scraper for crazyporn.xxx. The site runs Kernel Video Sharing
(KVS): scene pages carry the title, date, duration, artwork, categories, tags
and cast in server-rendered markup, and model pages live under
`/models/<slug>/`. Its player is an embedded Love4Porn (KVS) player. The
parser, HTTP/proxy/solver handling and the Stash fragment wiring live in the
shared [`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site
YAML, manifest and entry point.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Cloudflare

Every page answers a Cloudflare challenge on most egress routes; the direct
request cannot clear it. The runtime therefore requests the page through a
solver (FlareSolverr by default, or Byparr with `USE_SOLVER=byparr`) and reuses
the stored clearance while it is warm. See
[the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md) for solver setup and
shared behaviour.

- `KVS_FLARESOLVERR_URL` / `FLARESOLVERR_URL` — solver API (default
  `http://flaresolverr:8191/v1`, or `http://byparr:8191/v1` with
  `USE_SOLVER=byparr`).
- `KVS_FLARESOLVERR_TIMEOUT_MS` — per-solve budget in milliseconds (default
  `45000`).
- `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper or lower
  case); `NO_PROXY` is honoured. Pass `--proxy` to override for one run.

The solver's browser does not read the proxy environment, so the resolved
proxy is forwarded to the solver (as a FlareSolverr JSON proxy block or Byparr
`X-Proxy-*` headers). The solver API call itself is made directly.

## Downloads

The KVS yt-dlp extractor follows the embedded Love4Porn player for the media
URL. Because that host is behind the same challenge, a download needs a
Cloudflare clearance the solver cannot hand to a plain HTTP client; supply a
browser session (`--cookies`) plus `--impersonate` when downloading. Metadata
scraping is unaffected.

## Tests

```sh
python -m pytest scrapers/crazyporn/tests -q
```

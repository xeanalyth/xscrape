# HQPorner package

Stash script scraper and yt-dlp extractor for `hqporner.com`.

## Files

| File | Purpose |
| --- | --- |
| `hqporner.yml` | Stash script scraper. |
| `hqporner_scraper.py` | Stash script scraper and standalone CLI. |
| `yt_dlp_plugins/extractor/hqporner.py` | yt-dlp plugin (`HQPornerIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Cloudflare / FlareSolverr

See [the FlareSolverr guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md) for solver setup and
shared behaviour.

HQPorner currently answers this egress with a Cloudflare `Just a moment...`
challenge (HTTP 403). Both the Stash script and the yt-dlp plugin retry the
page through FlareSolverr when the direct request is blocked or returns a
challenge page.

Configure it with `HQPORNER_FLARESOLVERR_URL` or `FLARESOLVERR_URL`. The
default is `http://flaresolverr:8191/v1`, or `http://byparr:8191/v1` when
`USE_SOLVER=byparr`, which resolves inside the Stash container. The local
downloader runs on the host, so set `FLARESOLVERR_URL` to a host-reachable
address (for example `http://127.0.0.1:8191/v1`) in its service environment.

The solver is always contacted without the external proxy, but the configured
proxy is forwarded to its browser so challenge solves use the same egress as
direct requests (as a FlareSolverr JSON proxy block, or as Byparr `X-Proxy-*`
headers). In FlareSolverr mode the Stash scraper and yt-dlp plugin reuse named
sessions (`HQPORNER_FLARESOLVERR_SESSION`, default `hqporner` for Stash and
`hqporner-ytdlp` for yt-dlp); a dead session is recreated once. Byparr is
stateless, so sessions are skipped. Its challenge solves are not always reliable: repeated HQPorner requests have
timed out after 60-120 seconds until FlareSolverr is restarted. The Stash
scraper caps its request at 45 seconds to stay inside Stash's 60-second
scraper timeout; the yt-dlp plugin allows 120 seconds.

## Proxy

`hqporner.yml` runs the script, which honours `HQPORNER_PROXY`, then the
standard `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables. `NO_PROXY` is
honoured for environment proxies.

## Tests

The tests are offline and use recorded HTML fixtures.

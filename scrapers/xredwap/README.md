# xRedWap scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **xredwap.com**.

## Files

| File | Purpose |
| --- | --- |
| `xredwap.yml` | Stash script scraper. |
| `xredwap_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/xredwap.py` | yt-dlp plugin (`XRedWapIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `xredwap.yml` and `xredwap_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/xvid/video/<id>/<slug>` URLs or by title/filename. The site
has no performer catalogue, so performer actions are not provided.

## yt-dlp

Install the extractor with the repository installer, then download:

```bash
./install.sh --no-stash
yt-dlp "https://xredwap.com/xvid/video/<id>/<slug>"
```

The plugin returns the 3GP and MP4 XVideos CDN sources exposed on the page.

## CLI

```bash
python3 xredwap_scraper.py scene "https://xredwap.com/xvid/video/..."
python3 xredwap_scraper.py search "lesbian"
python3 xredwap_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy and availability

Proxy order: `--proxy`, `XREDWAP_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies. `curl` handles
HTTP(S) and SOCKS proxies.

A solver (FlareSolverr by default, or Byparr with `USE_SOLVER=byparr`) is used
as a fallback for Cloudflare/403/429/503 responses. See
[the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md) for solver setup and
shared behaviour. Set
`XREDWAP_FLARESOLVERR_URL` or `FLARESOLVERR_URL` (default
`http://flaresolverr:8191/v1`, or `http://byparr:8191/v1` with
`USE_SOLVER=byparr`). When either variable is set explicitly, any
request failure also falls back to the solver. The configured proxy is
forwarded to the solver's browser, so the solve uses the same egress as direct
requests; hosts excluded by `NO_PROXY` are fetched directly. In FlareSolverr
mode the Stash scraper and yt-dlp plugin reuse named sessions
(`XREDWAP_FLARESOLVERR_SESSION`, default `xredwap` for Stash and
`xredwap-ytdlp` for yt-dlp), rebuilding a dead session once; Byparr is
stateless. FlareSolverr
cannot fix the current `CONNECT 503`/direct-timeout block because the solver
host cannot reach xredwap.com either.

xredwap.com is unreachable from some networks and at times returned connection
timeouts or proxy `CONNECT 503` during development. The parser was built and
tested against recorded pages; it will work whenever the site is reachable from
your Stash host.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- Scene pages do not expose duration, tags, performers or upload date.
- Search results provide duration and thumbnail, but the scene page is fetched
  for the full title and poster.
- xRedWap is an adult site (18+). Respect its terms of service.

## Performer catalogue

None. `/pornstars`, `/models`, `/actors`, `/actresses`, `/stars` and `/channels`
are not routes on the WAP/XVideo embed site, and scene pages expose no model
links. The host also returns proxy CONNECT 503 / direct timeout, so no live
performer index could be confirmed.

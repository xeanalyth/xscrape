# yousex.me scraper

Stash scene metadata and a standalone Python CLI/script scraper for
**yousex.me**, plus an optional yt-dlp extractor for the embedded player.

YouSexMe does not host its own video files; scene pages embed an external
xVideos/XNXX player. The bundled yt-dlp plugin reads the site's own player
configuration, resolves the HLS/MP4 sources through the player backend, and
falls back to the upstream XVideos extractor if that resolver has no media.

## Files

| File | Purpose |
| --- | --- |
| `yousex.yml` | Stash script scraper. |
| `yousex_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/` | yt-dlp extractor for the embedded player. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `yousex.yml` and `yousex_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://yousex.me/id-<id>/<slug>/`, or search by
   title/filename.

Parsed fields:

- title
- release date
- duration
- thumbnail
- scene code / YouSexMe ID
- category tags

YouSexMe does not provide reliable performer or studio credits. The page's
"starring" value is the upstream source (`Xvideos`), not a performer.

## Search and solver

See [the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md) for solver setup and
shared behaviour.

Scene pages are directly fetchable. The `/find/?s=` search results are loaded
through a Cloudflare-protected AJAX endpoint, so the scraper uses a solver
(FlareSolverr by default, or Byparr with `USE_SOLVER=byparr`) for name search
when it is reachable.

Default endpoint:

```text
http://flaresolverr:8191/v1
```

With `USE_SOLVER=byparr` the default becomes `http://byparr:8191/v1`.

Override with:

```bash
export YOUSEX_FLARESOLVERR_URL=http://your-flaresolverr:8191/v1
# or
export FLARESOLVERR_URL=http://your-flaresolverr:8191/v1
```

In FlareSolverr mode the scraper reuses a named session
(`YOUSEX_FLARESOLVERR_SESSION`, default `yousex`), rebuilding it once if
FlareSolverr reports the browser or tab as gone; Byparr skips named sessions.
If the solver is unavailable, URL scraping still works and name search simply
returns no results.

## Standalone CLI

```bash
python3 yousex_scraper.py scene \
  "https://yousex.me/id-<id>/<slug>/"
python3 yousex_scraper.py search "Amateur Couples Swinging"
python3 yousex_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `YOUSEX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

The solver is always contacted without the external proxy, but the configured
proxy is forwarded to its browser (as a FlareSolverr JSON proxy block or Byparr
`X-Proxy-*` headers).

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- YouSexMe does not host its own media. The yt-dlp extractor resolves the
  XVideos/XNXX embed through the site's player backend; if that backend has no
  media, it falls back to the upstream XVideos URL, which may 404 when the
  source video has been removed.
- No performer or studio credits are available from the page.
- YouSexMe is an adult site (18+). Respect its terms of service.

## Performer catalogue

None. `/pornstars`, `/models`, `/actors`, `/actresses`, `/stars`, `/channels`
and `/porn-star` return 404. The site is a catalogue/proxy for external
XVideos/XNXX embeds and only links out to third-party pornstar directories.

## yt-dlp plugin

`yt_dlp_plugins/extractor/yousex.py` handles `yousex.me/id-<id>/...` and
`yousex.me/embed/<id>` URLs. It emits the player's HLS variants (360p/480p/720p
when offered) and the direct MP4, then writes the YouSex title, poster,
duration, tags and date. Install it with `./install.sh` from the repository
root, then run yt-dlp.

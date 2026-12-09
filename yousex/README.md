# yousex.me scraper

Stash scene metadata and a standalone Python CLI/script scraper for
**yousex.me**.

This is a Stash-only package. YouSexMe does not host its own video files; scene
pages embed an external xVideos player, so a site-specific yt-dlp extractor
would only add another indirection. Use the upstream xVideos URL/extractor when
media is available.

## Files

| File | Purpose |
| --- | --- |
| `yousex.yml` | Stash script scraper. |
| `yousex_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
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

## Search and FlareSolverr

Scene pages are directly fetchable. The `/find/?s=` search results are loaded
through a Cloudflare-protected AJAX endpoint, so the scraper uses FlareSolverr
for name search when it is reachable.

Default endpoint:

```text
http://flaresolverr:8191/v1
```

Override with:

```bash
export YOUSEX_FLARESOLVERR_URL=http://your-flaresolverr:8191/v1
# or
export FLARESOLVERR_URL=http://your-flaresolverr:8191/v1
```

If FlareSolverr is unavailable, URL scraping still works and name search simply
returns no results.

## Standalone CLI

```bash
python3 yousex_scraper.py scene \
  "https://yousex.me/id-26432613/amateur-couples-swinging-at-home-party/"
python3 yousex_scraper.py search "Amateur Couples Swinging"
python3 yousex_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `YOUSEX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

FlareSolverr is always contacted without the external proxy.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- No downloadable media is hosted by YouSexMe. The sample scene points to an
  xVideos source that currently returns `404`.
- No performer or studio credits are available from the page.
- YouSexMe is an adult site (18+). Respect its terms of service.

# Xfeed scraper

Stash script scraper and yt-dlp plugin for **xfeed.com**.

## Files

| File | Purpose |
| --- | --- |
| `xfeed.yml` | Stash script scraper. |
| `xfeed_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/xfeed.py` | yt-dlp plugin (`XfeedIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `xfeed.yml` and `xfeed_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scene metadata and the HLS media URL are exposed as JavaScript globals on the
watch page; `/s/?q=` search results are parsed from `window.VIDEOS_JSON`.

## CLI

```bash
python3 xfeed_scraper.py scene https://xfeed.com/video/Sara-B-2-X1Vc
```

## Proxy

Proxy order: `--proxy`, `XFEED_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`.
`NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

## Performer catalogue

None. `/pornstars`, `/models`, `/actors`, `/actresses` and `/stars` are video
tag listings (for example "Pornstars porno movies @ Xfeed"), not performer
profiles. `/pornstar/<name>`, `/model/<name>` and similar paths return an empty
generic listing. Scene pages expose uploader nickname and tags only. The site
is an adult site (18+); respect its terms of service.

# prnvids.com scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **prnvids.com**.

## Files

| File | Purpose |
| --- | --- |
| `prnvids.yml` | Stash script scraper. |
| `prnvids_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/prnvids.py` | yt-dlp plugin (`PrnVidsIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `prnvids.yml` and `prnvids_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://prnvids.com/<category>/<slug>/`, or search by
   title/filename.

Scene pages expose schema.org VideoObject microdata with the title,
description, duration, upload date, thumbnail, WordPress category/tag classes
and either a direct MP4 or an external embed URL.

PRNVIDS exposes an actor taxonomy at `/actor/<slug>/`. The package supports
`performerByURL`, `performerByName` (WordPress REST `actors` endpoint) and
`performerByFragment`.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/prnvids
ln -sfn "$PWD/yt_dlp_plugins" \
  ~/.config/yt-dlp/plugins/prnvids/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://prnvids.com/anal-intercourse/he-is-fucking-my-ass-close-up-cum-in-my-ass/"
```

PRNVIDS usually embeds an external player such as xHamster. The plugin returns
a transparent URL result for those embeds, so yt-dlp's own extractor handles
the media. Direct MP4/M3U8 pages are handled natively.

## Standalone CLI

```bash
python3 prnvids_scraper.py scene \
  "https://prnvids.com/anal-intercourse/he-is-fucking-my-ass-close-up-cum-in-my-ass/"
python3 prnvids_scraper.py search "anal orgie"
python3 prnvids_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `PRNVIDS_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- Most scenes embed an external host. If that host or video is gone (many old
  xHamster embeds now return 410), the extractor cannot recover the media.
- Scenes with a direct `contentUrl`, MP4 or M3U8 source work natively.
- PRNVIDS is an adult site (18+). Respect its terms of service.

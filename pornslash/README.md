# PornSlash scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **pornslash.com**.

## Files

| File | Purpose |
| --- | --- |
| `pornslash.yml` | Stash script scraper. |
| `pornslash_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/pornslash.py` | yt-dlp plugin (`PornSlashIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `pornslash.yml` and `pornslash_scraper.py` into your Stash scrapers
directory, then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/watch/<id>` and `/embed/<id>` URLs or by title/filename.
Performers work from `/pornstar/<slug>` and by name.

## yt-dlp

```bash
mkdir -p ~/.config/yt-dlp/plugins/pornslash
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornslash/yt_dlp_plugins
yt-dlp "https://www.pornslash.com/watch/P1xNo765gwa"
```

The plugin extracts the HLS master playlist from the watch page and exposes
the 144p–720p variants.

## CLI

```bash
python3 pornslash_scraper.py scene "https://www.pornslash.com/watch/P1xNo765gwa"
python3 pornslash_scraper.py search "latina"
python3 pornslash_scraper.py model "Lucy Everleigh"
python3 pornslash_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `PORNSLASH_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- Tags are the site's auto-generated long-tail tag list and can be noisy.
- The HLS host is a Cloudflare-tunnelled origin that can change per video.
- PornSlash is an adult site (18+). Respect its terms of service.

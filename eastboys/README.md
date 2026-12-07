# EastBoys scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **eastboys.com**.

## Files

| File | Purpose |
| --- | --- |
| `eastboys.yml` | Stash script scraper. |
| `eastboys_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/eastboys.py` | yt-dlp plugin (`EastBoysIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `eastboys.yml` and `eastboys_scraper.py` into your Stash scrapers
directory, then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/tour/eastboys-trailer/<id>/<slug>` URLs or by
title/filename. Performers work from `/actor-from-eastboys/<id>/<slug>` and by
name.

## yt-dlp

```bash
mkdir -p ~/.config/yt-dlp/plugins/eastboys
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/eastboys/yt_dlp_plugins
yt-dlp "https://www.eastboys.com/tour/eastboys-trailer/3701/example"
```

The public URL provides the free 720p trailer; full scenes are members-only.

## CLI

```bash
python3 eastboys_scraper.py scene "https://www.eastboys.com/tour/eastboys-trailer/..."
python3 eastboys_scraper.py search "Valentin Bonett"
python3 eastboys_scraper.py model "Valentin Bonett"
python3 eastboys_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `EASTBOYS_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- Only the public 720p trailer is available; full scenes require a membership.
- Model pages expose name and URL but little biography.
- EastBoys is an adult site (18+). Respect its terms of service.

# punishworld.com scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **punishworld.com**.

## Files

| File | Purpose |
| --- | --- |
| `punishworld.yml` | Stash script scraper. |
| `punishworld_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/punishworld.py` | yt-dlp plugin (`PunishWorldIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `punishworld.yml` and `punishworld_scraper.py` into your Stash
   scrapers directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://punishworld.com/<id>-<slug>/`, an
   `/embed/<id>` URL, or by title/filename. Performers work from
   `/actor/<id>-<slug>/` and by name.

Scene pages publish a schema.org `VideoObject` JSON-LD graph containing title,
description, duration, upload date, actors, tags and the direct CDN
`contentUrl`. Actor pages publish a schema.org `Person`. No browser is needed.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/punishworld
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/punishworld/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://punishworld.com/<id>-<slug>/"
```

## Standalone CLI

```bash
python3 punishworld_scraper.py scene https://punishworld.com/<id>-<slug>/
python3 punishworld_scraper.py search "whipping"
python3 punishworld_scraper.py model https://punishworld.com/actor/<id>-<name>/
python3 punishworld_scraper.py models "Penny Barber"
python3 punishworld_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `PUNISHWORLD_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` is used for proxied requests and supports HTTP(S) and SOCKS.

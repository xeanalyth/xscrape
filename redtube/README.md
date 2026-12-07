# RedTube scraper

Stash scene and performer metadata and a standalone Python CLI/script scraper
for **redtube.com**.

yt-dlp already ships a maintained built-in `RedTubeIE`, so this package does
not add a duplicate downloader plugin. Use regular `yt-dlp <url>` for
downloads.

## Files

| File | Purpose |
| --- | --- |
| `redtube.yml` | Stash script scraper. |
| `redtube_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `redtube.yml` and `redtube_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `https://www.redtube.com/<id>` URLs or by title/filename.
Performers work from `/pornstar/<slug>` and by name.

## CLI

```bash
python3 redtube_scraper.py scene https://www.redtube.com/102090921
python3 redtube_scraper.py search "latina"
python3 redtube_scraper.py model "Marseline Black"
python3 redtube_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `REDTUBE_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## yt-dlp

No plugin installation is needed:

```bash
yt-dlp "https://www.redtube.com/102090921"
```

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- RedTube does not publish birthday, height or weight on pornstar pages.
- The site is large and its markup changes periodically.
- RedTube is an adult site (18+). Respect its terms of service.

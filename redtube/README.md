# RedTube scraper

Stash scene and performer metadata and a standalone Python CLI/script scraper
for **redtube.com**.

The package also vendors its own yt-dlp extractor at
`yt_dlp_plugins/extractor/redtube.py`. It is adapted from the last built-in
`RedTubeIE` under the yt-dlp Unlicense, so downloads keep working if the
official extractor is ever removed.

## Files

| File | Purpose |
| --- | --- |
| `redtube.yml` | Stash script scraper. |
| `redtube_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/redtube.py` | Local yt-dlp extractor plugin. |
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

The package ships a local extractor plugin, derived from the official `RedTubeIE`
shipped with yt-dlp 2026.12.06. Re-check upstream when extraction regresses, so
install it like any other xscrape yt-dlp plugin (for example with
`tools/install_ytdlp_plugins.py`) and run:

```bash
yt-dlp "https://www.redtube.com/102090921"
```

Supported URLs are `/<id>` watch pages on `redtube.com`, country/language
subdomains such as `it.redtube.com`, the Brazilian `redtube.com.br` domain,
and `embed.redtube.com/?...id=<id>` players.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- RedTube does not publish birthday, height or weight on pornstar pages.
- The site is large and its markup changes periodically.
- RedTube is an adult site (18+). Respect its terms of service.

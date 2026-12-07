# TNAFlix scraper

Stash scene and performer metadata and a standalone Python CLI/script scraper
for **tnaflix.com**.

yt-dlp already ships a maintained built-in `TNAFlixIE`, so this package does
not add a duplicate downloader plugin. Use regular `yt-dlp <url>` for
downloads.

## Files

| File | Purpose |
| --- | --- |
| `tnaflix.yml` | Stash script scraper. |
| `tnaflix_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `tnaflix.yml` and `tnaflix_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/<category>/<slug>/video<id>` URLs or by title/filename.
Performers work from `/profile/<slug>` and by name.

## CLI

```bash
python3 tnaflix_scraper.py scene "https://www.tnaflix.com/anal-porn/example/video7555021"
python3 tnaflix_scraper.py search "petite anal"
python3 tnaflix_scraper.py model "Lacey Starr"
python3 tnaflix_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `TNAFLIX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## yt-dlp

No plugin installation is needed:

```bash
yt-dlp "https://www.tnaflix.com/anal-porn/example/video7555021"
```

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- Scene pages usually do not list performers, so scene performer metadata is
  empty; profile pages work by URL/name.
- Profile pages expose name and image but little biography.
- TNAFlix is an adult site (18+). Respect its terms of service.

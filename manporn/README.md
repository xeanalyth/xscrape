# ManPorn scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **manporn.xxx**.

`manporn.com` currently redirects to a webcam site; the gay tube is
**manporn.xxx**. This package targets that domain.

## Files

| File | Purpose |
| --- | --- |
| `manporn.yml` | Stash script scraper. |
| `manporn_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/manporn.py` | yt-dlp plugin (`ManPornIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `manporn.yml` and `manporn_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/videos/<id>/<slug>/` URLs or by title/filename. Performers
work from `/models/<slug>/` and by name.

## yt-dlp

```bash
mkdir -p ~/.config/yt-dlp/plugins/manporn
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/manporn/yt_dlp_plugins
yt-dlp "https://manporn.xxx/videos/3414133/example/"
```

The plugin returns the 480p and 1080p MP4s exposed by the page.

## CLI

```bash
python3 manporn_scraper.py scene "https://manporn.xxx/videos/..."
python3 manporn_scraper.py search "twink"
python3 manporn_scraper.py model "Armond Rizzo"
python3 manporn_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `MANPORN_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- Scene pages do not list performers, so scene performer metadata is empty.
- Model pages expose name and URL but little biography.
- manporn.xxx is an adult site (18+). Respect its terms of service.

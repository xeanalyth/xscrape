# xcavy.com scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **xcavy.com**.

## Files

| File | Purpose |
| --- | --- |
| `xcavy.yml` | Stash script scraper. |
| `xcavy_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/xcavy.py` | yt-dlp plugin (`XcavyIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `xcavy.yml` and `xcavy_scraper.py` into your Stash scrapers directory
   (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://xcavy.com/videos/<id>/<slug>/` or an
   `/embed/<id>` URL. Performers work from `/models/<slug>/`.

The scraper reads the player `<video>` element, Open Graph tags and the
schema.org `VideoObject` JSON-LD block. No browser is required.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/xcavy
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/xcavy/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://xcavy.com/videos/1652/lala-and-the-bizarre-dungeon-gallery/"
```

## Standalone CLI

```bash
python3 xcavy_scraper.py scene https://xcavy.com/videos/1652/example/
python3 xcavy_scraper.py search "latex bondage"
python3 xcavy_scraper.py model https://xcavy.com/models/mia-khalifa/
python3 xcavy_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `XCAVY_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` is used for proxied requests and supports HTTP(S) and SOCKS.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- xcavy pages usually do not list performers on the scene page, so scene
  performer metadata is empty. Performer pages still scrape by URL/name.
- The site template and JSON-LD fields can change without notice.
- xcavy.com is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

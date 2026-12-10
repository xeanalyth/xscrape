# TheFantazy scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **thefantazy.com**.

## Files

| File | Purpose |
| --- | --- |
| `thefantazy.yml` | Stash script scraper. |
| `thefantazy_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/thefantazy.py` | yt-dlp plugin (`TheFantazyIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `thefantazy.yml` and `thefantazy_scraper.py` into your Stash scrapers
directory, then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/video/<id-or-slug>` URLs or by title/filename. The site does
not expose a separate performer catalogue.

## yt-dlp

```bash
mkdir -p ~/.config/yt-dlp/plugins/thefantazy
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/thefantazy/yt_dlp_plugins
yt-dlp "https://thefantazy.com/video/5e836692fb59747046875e53"
```

The plugin gets a client-token cookie from `api.thefantazy.com`, then fetches
`/pub/video-sources/<video-id>`. Free videos usually expose a 360p source;
higher/original qualities may be paywalled or marked blocked.

## CLI

```bash
python3 thefantazy_scraper.py scene "https://thefantazy.com/video/5e836692fb59747046875e53"
python3 thefantazy_scraper.py search "zefirka"
python3 thefantazy_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `THEFANTAZY_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- The page is Next.js/RSC, so parsing relies on JSON-LD plus rendered links.
- Media URLs come from the public API and depend on its client-token cookie.
- Free accounts/videos may only get 360p; blocked sources are skipped.
- TheFantazy is an adult site (18+). Respect its terms of service.

## Performer catalogue

None. `/pornstars`, `/models`, `/actors`, `/actresses` and `/stars` return 404.
`/channels` lists studios/content channels only, and scene pages carry tags and
channels but no model links. "Pornstar" appears only in video titles.

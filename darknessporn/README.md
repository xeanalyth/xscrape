# darknessporn.com scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **darknessporn.com**.

## Files

| File | Purpose |
| --- | --- |
| `darknessporn.yml` | Stash script scraper. |
| `darknessporn_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/darknessporn.py` | yt-dlp plugin (`DarknessPornIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `darknessporn.yml` and `darknessporn_scraper.py` into your Stash
   scrapers directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://darknessporn.com/<id>-<slug>/`, an
   `/embed/<id>` URL, or by title/filename. Performers work from
   `/actor/<id>-<slug>/` and by name.

Scene pages publish a schema.org `VideoObject` JSON-LD graph containing title,
description, duration, upload date, actors, tags and the direct CDN
`contentUrl`. Actor pages publish a schema.org `Person`. No browser is needed.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/darknessporn
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/darknessporn/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://darknessporn.com/123418-step-dad-punishes-in-dungeon/"
```

## Standalone CLI

```bash
python3 darknessporn_scraper.py scene https://darknessporn.com/123418-example/
python3 darknessporn_scraper.py search "step dad punishes"
python3 darknessporn_scraper.py model https://darknessporn.com/actor/11478-lydia-black/
python3 darknessporn_scraper.py models "Lydia Black"
python3 darknessporn_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `DARKNESSPORN_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` is used for proxied requests and supports HTTP(S) and SOCKS.

The site occasionally serves a Cloudflare challenge to non-browser clients. A
normal browser User-Agent is sent; if challenges persist, scrape from the same
network/session that can already open the site, or use the configured proxy.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- Actor pages expose little beyond name, image and URL; biography, birthday,
  height and weight are not published consistently.
- The site's CSS class names and JSON-LD fields can change without notice.
- darknessporn.com is an adult site (18+). Respect its terms of service and
  avoid aggressive request rates.

# TNAFlix scraper

Stash scene and performer metadata and a standalone Python CLI/script scraper
for **tnaflix.com**.

TNAFlix scene pages expose the signed MP4 qualities directly in an HTML5
`<video>` element; older pages use a signed `.fid` XML document. This package
vendors a self-contained yt-dlp extractor (`TNAFlixIE`) for both layouts, so
downloads do not depend on the bundled yt-dlp extractor staying in place.

## Files

| File | Purpose |
| --- | --- |
| `tnaflix.yml` | Stash script scraper. |
| `tnaflix_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/tnaflix.py` | yt-dlp plugin (`TNAFlixIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `tnaflix.yml` and `tnaflix_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/<category>/<slug>/video<id>` URLs or by title/filename.
Scene metadata includes the description, duration, date, image, categories,
tags and tagged performers. Title lookups fetch the best matching scene page so
tags, description and performers are populated, not just the search row.
Performers work from `/profile/<slug>` and by name.

## CLI

```bash
python3 tnaflix_scraper.py scene "https://www.tnaflix.com/<category>/example/video<id>"
python3 tnaflix_scraper.py search "petite anal"
python3 tnaflix_scraper.py model "Lacey Starr"
python3 tnaflix_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `TNAFLIX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## yt-dlp

The plugin (adapted from the official `TNAFlixIE` in yt-dlp 2026.12.06) accepts
`/<category>/<slug>/video<id>` scene URLs on
`tnaflix.com`/`www.tnaflix.com` and `player.tnaflix.com/video/<id>` embeds:

```bash
yt-dlp "https://www.tnaflix.com/<category>/<slug>/video<id>"
```

It exposes the 720p/480p/360p/240p/144p sources the player lists, with the
JSON-LD title, description, duration and thumbnail. The legacy
`.fid` XML layout is still supported as a fallback.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- Scene performers come from the page's tagged performer badges; untagged
  scenes return no performers while profile pages work by URL/name.
- Profile pages expose name and image but little biography.
- TNAFlix is an adult site (18+). Respect its terms of service.

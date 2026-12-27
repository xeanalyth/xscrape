# EMPFlix scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **empflix.com**.

EMPFlix is part of the TNAFlix network. Scene pages publish schema.org
`VideoObject` JSON-LD, a `#video-data` tag list and a plain `<video><source>`
player with signed MP4 qualities. Scene URLs accept an optional locale prefix
(`/fr/.../video<id>`), the short `/video/<id>` form and legacy
`/videos/<slug>-<id>.html` links. Performer profiles live at `/profile/<slug>`
(with optional locale prefix).

## Files

| File | Purpose |
| --- | --- |
| `empflix.yml` | Stash script scraper. |
| `empflix_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/empflix.py` | yt-dlp plugin (`EMPFlixIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `empflix.yml` and `empflix_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/<locale>/<category>/<slug>/video<id>` URLs (locale
optional), `/video/<id>`, `/videos/<slug>-<id>.html` and `player.empflix.com`
embed URLs, or by title/filename. Scene metadata includes the description,
duration, date, image, categories and tags. Title lookups fetch the best
matching scene page so tags and description are populated, not just the search
row. Performers work from `/profile/<slug>` (locale optional) and by name.

## CLI

```bash
python3 empflix_scraper.py scene "https://www.empflix.com/<category>/<slug>/video<id>"
python3 empflix_scraper.py search "petite blonde teen"
python3 empflix_scraper.py model "Riley Reid"
python3 empflix_scraper.py models "Riley Reid"
python3 empflix_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `EMPFLIX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured.

## yt-dlp

The plugin (`EMPFlixIE`) accepts locale-prefixed scene URLs, legacy
`/videos/...html` links, `/video/<id>` pages and `player.empflix.com/video/<id>`
embeds on `empflix.com`:

```bash
yt-dlp "https://www.empflix.com/<category>/<slug>/video<id>"
```

It exposes the 720p/480p/360p/240p/144p signed MP4 sources from the page's
`<video>` element, with the JSON-LD title, description, duration, upload date,
tags and thumbnail. Older pages without inline sources fall back to the
`/ajax/video-player/<id>` markup.

### Upstream snapshot

yt-dlp 2026.12.12 ships an `EMPFlixIE` in `yt_dlp.extractor.tnaflix`, but its
`_VALID_URL` only accepts the bare legacy `/<category>/<slug>/video<id>` and
`/videos/...` forms without a locale prefix, and it builds formats from the
AJAX player endpoint. The refreshed plugin replaces it and reads the current
inline `<source>` element directly.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded page fragments and tests never touch the network.

## Limitations

- Scene pages mark only the uploader profile badge; cast is not linked from
  scene pages, so scene lookups do not return performers. Performer profiles
  work from `/profile/<slug>` and by name.
- Performer profiles expose only the name and image; the site does not render a
  biography or physical details.
- EMPFlix is an adult site (18+). Respect its terms of service.

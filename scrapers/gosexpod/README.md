# gosexpod.com scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **gosexpod.com**.

## Files

| File | Purpose |
| --- | --- |
| `gosexpod.yml` | Stash script scraper. |
| `gosexpod_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/gosexpod.py` | yt-dlp plugin (`GosexPodIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `gosexpod.yml` and `gosexpod_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from
   `https://www.gosexpod.com/videos/<slug>--<id>.html`, search by title or
   filename, or scrape a performer from
   `https://www.gosexpod.com/pornstars/indexpornstars.php?pornstar=<slug>` or
   by name.

Scene pages publish a schema.org `VideoObject` JSON-LD block with the title,
description, upload date, duration, actors, keywords and thumbnail. The
visible details block adds linked performers, categories, tags and the `Site`
studio. Older scenes only expose performers and a description; categories and
tags are returned when the page has them.

Performer pages expose the name and canonical URL in the heading. The site
does not publish biographies or profile photos, so performers are metadata-only.

## Install the yt-dlp plugin

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://www.gosexpod.com/videos/<slug>--<id>.html"
```

The plugin reads the signed MP4 `<source>` entries from the HTML5 player and
the metadata from the page's JSON-LD and details block. It sends the scene page
as the `Referer` and a browser User-Agent.

## Standalone CLI

```bash
python3 gosexpod_scraper.py scene \
  "https://www.gosexpod.com/videos/<slug>--<id>.html"
python3 gosexpod_scraper.py search "scene title"
python3 gosexpod_scraper.py model \
  "https://www.gosexpod.com/pornstars/indexpornstars.php?pornstar=<slug>"
python3 gosexpod_scraper.py models "Emma Mae"
python3 gosexpod_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

Title search requests `/search/videos.php?q=<query>&righttab=&page=1` and reads
the scene cards from the first page (48 results). The site orders results by
its own relevance ranking; a full long title can bury an older scene, so
`sceneByFragment` retries with the last few significant title words when the
first query has no confident match. `sceneByName` returns the first page as-is
for Stash to present.

## Proxy

Proxy order: `--proxy`, `GOSEXPOD_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Tests

```bash
python3 -m pytest scrapers/gosexpod/tests -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- Some older scene pages omit linked categories and tags, and their search
  cards show `...` instead of tags; the scraper returns what the page exposes.
- Performer pages have no biography, measurements, aliases or profile image.
- The site is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

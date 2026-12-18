# BigFuck package

Stash script scraper, standalone Python CLI and yt-dlp extractor for
**bigfuck.tv**.

## Files

| File | Purpose |
| --- | --- |
| `bigfuck.yml` | Stash script scraper. |
| `bigfuck_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/bigfuck.py` | `BigFuckIE` yt-dlp extractor plugin. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Stash actions

- Scenes: `sceneByURL`, `sceneByName`, `sceneByFragment`,
  `sceneByQueryFragment`.
- Performers: `performerByURL`, `performerByName`, `performerByFragment`.

Scene pages live at `/video/<id>/<slug>/` (embed pages at
`/embed/<id>/<slug>`). The scraper reads the schema.org `VideoObject` and
`Person` JSON-LD for title, poster, duration, upload date, channel studio,
cast, categories and tags. Search cards at `/s/<query>/` supply title,
canonical URL, thumbnail, duration and card date. Performer pages at
`/stars/<slug>/` supply name, canonical URL, image, aliases, gender,
birthdate, country, height, weight and biography.

The generic scene description on BigFuck is site boilerplate, so `details` is
omitted unless a page provides real description text.

## yt-dlp

Install with the repository installer:

```sh
./install.sh --no-stash
```

`BigFuckIE` reads the Astro `GalleryPlayer` island props and exposes the signed
progressive MP4 URL plus the HLS playlist as a fallback, along with title,
duration, upload date, thumbnail, cast, channel, categories and tags.

```bash
yt-dlp 'https://bigfuck.tv/video/<id>/<slug>/'
```

## Standalone CLI

```bash
python3 bigfuck_scraper.py scene 'https://bigfuck.tv/video/<id>/<slug>/'
python3 bigfuck_scraper.py search 'scene title'
python3 bigfuck_scraper.py performer 'https://bigfuck.tv/stars/<slug>/'
python3 bigfuck_scraper.py performers 'Performer Name'
python3 bigfuck_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `BIGFUCK_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies.

## Tests

```sh
python3 -m pytest scrapers/bigfuck/tests -q
```

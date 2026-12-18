# eros.ws scraper

Stash scene and performer metadata for **eros.ws**, plus a standalone Python
CLI.

eros.ws is a catalogue and preview site, not a video host. Scene pages link the
full videos to external stores such as Xvideos Red, XNXX Gold and MetArt.

## Files

| File | Purpose |
| --- | --- |
| `eros.yml` | Stash script scraper. |
| `eros_scraper.py` | Standalone CLI and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `eros.yml` and `eros_scraper.py` into your Stash scrapers directory, then
reload scrapers in **Settings → Metadata Providers**.

- Scene URLs: `/<slug>/<YYYY-MM-DD>/`
- Performer URLs: `/model/<slug>/`
- Scene title search: `/?s=<query>` feeds `sceneByName`, `sceneByFragment` and
  `sceneByQueryFragment`.
- Performer search: `/models/?name=<query>` feeds `performerByName` and
  `performerByFragment`.

Scene pages supply the title, description, date, duration, studio, performers,
tags and thumbnail from schema.org `VideoObject` JSON-LD and the rendered page.
Model pages supply the name and URL.

## CLI

```bash
python3 eros_scraper.py scene "https://eros.ws/<slug>/<YYYY-MM-DD>/"

python3 eros_scraper.py search "<title>"

python3 eros_scraper.py performer "https://eros.ws/model/<slug>/"

python3 eros_scraper.py performers "<name>"

python3 eros_scraper.py batch scene_urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `EROS_PROXY`, `EROSWS_PROXY`, `HTTPS_PROXY`,
`HTTP_PROXY`, `ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.
SOCKS proxies are supported through `curl`.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded page snippets and tests never touch the network.

## Limitations

- Full videos are paid or membership-gated on the hosting stores, so the
  package ships metadata only and no yt-dlp extractor.
- Model pages do not expose a profile image or biography; the page's Open
  Graph image is a scene thumbnail, so the performer fragment keeps only the
  name and URL.
- Some preview images are regional and are omitted when the page does not
  serve a thumbnail.
- Studio pages are not scraped because Stash has no studio URL action.

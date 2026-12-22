# King Twinks scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **kingtwinks.com**.

## Files

| File | Purpose |
| --- | --- |
| `kingtwinks.yml` | Stash script scraper. |
| `kingtwinks_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/kingtwinks.py` | yt-dlp plugin (`KingTwinksIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

Scene URLs use `/view/gallery-<id>-<slug>.html`. Scene pages supply the title,
gallery ID, poster, categories/tags, linked pornstars, channel studio and
relative upload date. Performer pages live at `/pornstar/<slug>` and supply the
name and URL; name lookup derives the slug and verifies the profile page.
Title search runs through `/search/<query>`.

## yt-dlp

The extractor resolves the direct signed MP4 source from the page's `<video>`
element, with poster, tags, cast and relative upload date.

```bash
./install.sh --no-stash
yt-dlp "https://www.kingtwinks.com/view/gallery-<id>-<slug>.html"
```

## CLI

```bash
python3 kingtwinks_scraper.py scene "https://www.kingtwinks.com/view/gallery-<id>-<slug>.html"
python3 kingtwinks_scraper.py search "scene title"
python3 kingtwinks_scraper.py performer "Alexa Bold"
python3 kingtwinks_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `KINGTWINKS_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- Scene pages show a relative upload date (for example "5 years ago"), which is
  converted to an approximate date.
- Performer profile pages expose only a name; the performer listing cards carry
  the images, so performer artwork is not returned.
- The site is an adult tube (18+). Respect its terms of service.

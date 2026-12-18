# MegaTube scraper

Stash scene and performer metadata for **megatube.xxx**, plus a yt-dlp
extractor and a standalone Python CLI.

MegaTube is a KVS aggregator with a custom theme. Scene pages live at
`https://www.megatube.xxx/videos/<id>/<slug>/` and expose metadata through Open
Graph tags, the `#mt-video` player attributes and the server-rendered "About"
block. Performer pages live at `https://www.megatube.xxx/<slug>.pornstar`.

## Files

| File | Purpose |
| --- | --- |
| `megatube.yml` | Stash script scraper. |
| `megatube_scraper.py` | Standalone CLI and Stash script scraper. |
| `yt_dlp_plugins/extractor/megatube.py` | yt-dlp extractor plugin (`MegaTubeIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and page fixtures. |

## Install

Copy `megatube.yml` and `megatube_scraper.py` into your Stash scrapers
directory (or install the package from the xscrape index), then reload
scrapers in **Settings → Metadata Providers**.

- Scene URLs: `/videos/<id>/<slug>/` (an embed path under `/videos/` redirects
  to the canonical page).
- Performer URLs: `/<slug>.pornstar`.
- Scene search: `/search/?q=<query>` feeds `sceneByName`, `sceneByFragment` and
  `sceneByQueryFragment`.
- Performer lookup: the direct `/<slug>.pornstar` page first, then the cast of
  matching scene cards.

Scene pages supply the title, description, poster, duration, relative date,
paysite studio, pornstars and categories/tags. The package also ships a yt-dlp
extractor that reads the HD and SD MP4 URLs from the player element.

## Standalone CLI

```bash
python3 megatube_scraper.py scene "https://www.megatube.xxx/videos/<id>/<slug>/"

python3 megatube_scraper.py search "<title>"

python3 megatube_scraper.py performer "https://www.megatube.xxx/<slug>.pornstar"

python3 megatube_scraper.py performers "<name>"

python3 megatube_scraper.py batch scene_urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `MEGATUBE_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies, and SOCKS proxies are normalised to `socks5h://` and handled by
`curl`.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded page snippets and tests never touch the network.

## Limitations

- The scene page only shows a relative upload age such as `3 years ago`, so
  the scene date is an approximate date derived from that text.
- The studio is the linked paysite (`/<slug>.porn-review`), not MegaTube
  itself, because MegaTube aggregates scenes from other studios.
- Most performer pages have no image or biography; those fields are omitted
  when the page does not provide them.
- Studio and tag pages are listing pages only; Stash has no studio URL action
  and tags are scraped from scene pages.

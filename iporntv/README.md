# iPornTV scraper

Stash script scraper and yt-dlp extractor for **iporntv.net**.

## Files

| File | Purpose |
| --- | --- |
| `iporntv.yml` | Stash script scraper. |
| `iporntv_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/iporntv.py` | yt-dlp media extractor. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>/` pages.
- `sceneByName` — `/s/<query>/` search results.
- `sceneByQueryFragment` / `sceneByFragment` — selected search result or file title.
- `performerByURL` — `/pornstar/<slug>/` pages (name and URL).
- `performerByName` / `performerByFragment` — slug lookup for the performer name.

Scene metadata comes from the page's schema.org `VideoObject` JSON-LD and the
`data-setup` favourite button:

- title, code, URL, description, date and duration;
- thumbnail and category keywords;
- performers from the JSON-LD `actor` list, with profile URLs and images from
  the `data-setup` model list.

The site does not publish a separate studio/channel, so the studio is set to
`iPornTV`. Performer pages are video listings without a bio or portrait, so
performer metadata is limited to name and profile URL.

## CLI

```bash
python3 iporntv_scraper.py scene \
  "https://iporntv.net/video/735215/slim-brunette-natalie-brooks-pegs-her-sissy-hubby-then-brings-two-bbc-guys-in-front-of-him/"

python3 iporntv_scraper.py performer \
  "https://iporntv.net/pornstar/natalie-brooks/"

python3 iporntv_scraper.py search "natalie brooks" --limit 10
```

## yt-dlp

The watch page embeds a JW Player config whose source is an HLS playlist even
though the URL path ends in `.mp4/`. The bundled extractor labels it correctly
and expands the HLS variants.

## Proxy

Proxy order: `--proxy`, `IPORNTV_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest tests/
```

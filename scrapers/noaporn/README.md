# Noa Porn scraper

Stash metadata scraper and yt-dlp extractor for **noaporn.com**, an index of
videos hosted by Pornhub and XVideos.

No matching community scraper was found in the installed community scraper
tree, so this package was added independently rather than adopted from an
existing copy.

## Files

| File | Purpose |
| --- | --- |
| `noaporn.yml` | Stash script scraper definition. |
| `noaporn_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `yt_dlp_plugins/extractor/noaporn.py` | yt-dlp plugin (`NoaPornIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, Stash and yt-dlp plugin tests. |

## Stash actions

- `sceneByURL` — `/video/<embedId>/<slug>`.
- `sceneByName` — `/api/search?q=<query>` result cards.
- `sceneByQueryFragment` — selected scene URL or title lookup.
- `sceneByFragment` — downloader filename/title lookup.
- `performerByURL` — `/pornstar/<slug>`.
- `performerByName` — `/api/suggest?q=<name>` pornstar suggestions.
- `performerByFragment` — selected performer URL or name lookup.

Scene pages come from the public JSON API and supply the title, `embedId` as
`code`, canonical scene URL, publish date, duration, artwork, source studio
(Pornhub or XVideos), linked performers, categories and tags. Performer lookup
supplies the name and profile URL. Scene-name search strips media extensions,
resolution tags and site branding before querying the API.

## yt-dlp

`NoaPornIE` reads the Angular SSR `ng-state` JSON and schema.org `VideoObject`
JSON-LD to find the source `embedId`, then delegates transparently to the
bundled Pornhub or XVideos extractor. A page that points back to Noa Porn or
has no source is reported as an extraction error.

```sh
yt-dlp 'https://noaporn.com/video/<embedId>/<slug>'
```

## Proxy

Proxy order: `NOAPORN_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY`
(upper or lower case). `NO_PROXY` is honoured for environment proxies. `curl`
is used when available for proxy and compression support.

## CLI

```bash
python3 noaporn_scraper.py scene 'https://noaporn.com/video/<embedId>/<slug>'
python3 noaporn_scraper.py search 'scene title'
python3 noaporn_scraper.py performer https://noaporn.com/pornstar/<slug>
python3 noaporn_scraper.py performers 'Performer Name'
python3 noaporn_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest scrapers/noaporn/tests -q
```

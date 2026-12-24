# JizzBunker scraper

Stash scene metadata and a yt-dlp extractor for **jizzbunker.com** and
its **jizzbunker2.com** mirror.

## Files

| File | Purpose |
| --- | --- |
| `jizzbunker.yml` | Stash script scraper. |
| `jizzbunker_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/jizzbunker.py` | yt-dlp plugin (`JizzBunkerIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment` and `sceneByQueryFragment`.

Scene URLs use `/<id>/<slug>.html`; embed URLs use `/embed/<id>` and resolve
to the canonical scene URL. Scene pages supply the title, scene ID, canonical
URL, poster, duration, upload date and tags from the schema.org `VideoObject`
JSON-LD block, the tag row and the video info stats. Title search runs through
`/search?query=<query>`.

The site has no performer profile pages and scene pages do not link model
profiles, so no performer actions are declared.

## yt-dlp

The extractor resolves the signed direct MP4 source from the page's player
script, with poster, duration, upload date and tags. It accepts both the
`jizzbunker.com` and `jizzbunker2.com` hosts; Stash URLs on the mirror resolve
to the canonical `jizzbunker.com` scene URL.

```bash
./install.sh --no-stash
yt-dlp "https://jizzbunker.com/<id>/<slug>.html"
```

## CLI

```bash
python3 jizzbunker_scraper.py scene "https://jizzbunker.com/<id>/<slug>.html"
python3 jizzbunker_scraper.py search "scene title"
python3 jizzbunker_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `JIZZBUNKER_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- The signed media URL expires, so the extractor and scraper re-read the scene
  page for each lookup.
- Embed pages do not expose the upload date or tags, so those fields are
  omitted when scraping an embed URL.
- The site is an adult tube (18+). Respect its terms of service.

# 2beeg package

Stash script scraper, standalone Python CLI and yt-dlp extractor for
**2beeg.me** (also served at `2beeg.mobi`).

## Files

| File | Purpose |
| --- | --- |
| `2beeg.yml` | Stash script scraper. |
| `2beeg_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/twobeeg.py` | `TwoBeegIE` yt-dlp extractor plugin. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Stash actions

- Scenes: `sceneByURL`, `sceneByName`, `sceneByFragment`,
  `sceneByQueryFragment`.

Scene pages live at `/video/<id>/<slug>.html`. The scraper reads the page
title, canonical URL, poster, duration, relative upload age, video code and
category links from `/tube/...`. Related scene cards are parsed from tag
listing pages at `/tube/<slug>.html`.

The site's search form resolves a query to a tag slug, not a full-text title
search. `sceneByName`, `sceneByFragment` and `sceneByQueryFragment` therefore
search the tag catalogue and return matches when the query names an existing
tag; a full scene title usually returns no result.

2beeg has no performer, studio or per-scene description pages, so those fields
are omitted.

## yt-dlp

Install with the repository installer:

```sh
./install.sh --no-stash
```

`TwoBeegIE` reads the direct MP4 URL from `og:video:url` / `<source>` and
returns title, duration, thumbnail and category tags.

```bash
yt-dlp 'https://2beeg.me/video/<id>/<slug>.html'
```

## Standalone CLI

```bash
python3 2beeg_scraper.py scene 'https://2beeg.me/video/<id>/<slug>.html'
python3 2beeg_scraper.py search 'amateur' --limit 10
python3 2beeg_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `TWOBEEG_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. The host rejects the full Chrome User-Agent string on this edge, so
the scraper uses a minimal `Mozilla/5.0` token and falls back to `curl` when
`urllib` receives a 403.

## Tests

```sh
python3 -m pytest scrapers/2beeg/tests -q
```

# BDSMStreak scraper

Scene and performer metadata, a local yt-dlp extractor and a standalone CLI for
**bdsmstreak.com** (served from the bare domain and the `v3` subdomain).

## Contents

| Path | Purpose |
| --- | --- |
| `bdsmstreak.yml` | Stash script scraper definition. |
| `bdsmstreak_scraper.py` | Site parser, standalone CLI and `--stash` script scraper. |
| `yt_dlp_plugins/extractor/bdsmstreak.py` | yt-dlp plugin (`BdsmstreakIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, CLI and extractor tests with recorded HTML fixtures. |

## Community check

No covering community scraper was found in the installed community scraper
tree, the local community backup or the upstream collection.

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>`, `/video/<id>/` and legacy
  `/playertw/<id>` embed links.
- `sceneByName`, `sceneByFragment`, `sceneByQueryFragment` — title and filename
  lookup through `/search?q=<query>`, returning each card's thumbnail URL for
  Scrape Orchestrator candidates.
- `performerByURL` — `/performer/<slug>` profiles.
- `performerByName`, `performerByFragment` — lookup through
  `/performers?q=<query>`.

Video pages expose a schema.org `VideoObject` block (title, description,
upload date, duration, thumbnail, view count), a direct MP4 source, category
and performer links, and tag chips. Performer profiles expose a schema.org
`Person` block, a bio and a profile photo. Final scene and performer lookups
embed artwork as data URIs through the shared image helper; search results keep
remote image URLs.

The site does not expose a studio field or performer aliases/physical details,
so those fields are left empty. The scene page's tag chips are returned as
normalised Stash tags alongside the video category.

## yt-dlp

The local plugin reads the schema.org `VideoObject` and `<video><source>` tags
to return the free direct MP4 rendition with title, description, thumbnail,
upload date, duration and view count. It also resolves `/playertw/<id>` embed
pages through their canonical video URL.

```sh
python3 tools/run_ytdlp.py --simulate --dump-single-json \
  'https://v3.bdsmstreak.com/video/<id>/<slug>'
```

yt-dlp's generic extractor can follow the `og:video` meta tag, but this plugin
keeps the dedicated extractor behaviour, metadata and explicit 720p format
label for the site's current markup.

## Proxy

Proxy order: `BDSMSTREAK_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` and
`ALL_PROXY` (upper or lower case). Requests use `curl_cffi` browser
impersonation when available and fall back to `curl`/`urllib`. No proxy address
or credential is hard-coded.

## Index discovery

`bdsmstreak_scraper.py --index` reads the cards on the manifest `index_url`
(`https://v3.bdsmstreak.com/`) and returns clean scene URLs and titles.
`--index-kind performer` lists performer cards from `/performers`.

## Standalone CLI

```sh
python3 bdsmstreak_scraper.py scene \
  'https://v3.bdsmstreak.com/video/<id>/<slug>'
python3 bdsmstreak_scraper.py search '<scene title>'
python3 bdsmstreak_scraper.py performer \
  'https://v3.bdsmstreak.com/performer/<slug>'
python3 bdsmstreak_scraper.py performers '<performer name>'
python3 bdsmstreak_scraper.py batch urls.txt --out results.jsonl
```

The Stash protocol uses the explicit `--stash <camelCaseOperation>` form and
reads a JSON fragment from stdin.

## Tests

```sh
python3 -m pytest scrapers/bdsmstreak/tests -q
```

BDSMStreak is an adult site (18+). Respect its terms of service.

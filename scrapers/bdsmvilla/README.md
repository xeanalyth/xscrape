# BdsmVilla scraper

Stash scene, performer and gallery metadata scraper for **bdsmvilla.com**, with a
local yt-dlp extractor and standalone CLI.

BdsmVilla is a Next.js BDSM tube. Its pages are backed by a public JSON API, so
the scraper never renders JavaScript or parses the page shell. Scene, performer
and album pages under `/video/<id>/<slug>`, `/models/<slug>` and `/album/<id>`
are read through the API.

## Files

| Path | Purpose |
| --- | --- |
| `bdsmvilla.yml` | Stash script scraper definition. |
| `bdsmvilla_scraper.py` | Site API client, parsers, standalone CLI and `--stash` script scraper. |
| `yt_dlp_plugins/extractor/bdsmvilla.py` | yt-dlp plugin (`BdsmvillaIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, CLI, action and extractor tests with recorded API fixtures. |

## Community check

No covering community scraper was found in the installed community scraper
tree or the local community backup. BdsmVilla embeds the older BDSMStreak player
for some records, and the separate BDSMStreak package covers that site's own
pages; this package owns the bdsmvilla.com catalogue, galleries and API.

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>`, `/video/<id>` and the
  `bdsmstreak.com/embed/<id>` player alias.
- `sceneByName`, `sceneByFragment`, `sceneByQueryFragment` — title and filename
  lookup through the search API. Titles containing stopwords such as `with` or
  `and` are retried without them, because the site search returns no matches
  for those full strings. Best-match lookups re-read the full video record.
  `sceneByName` is wrapped by the shared image-stripping helper.
- `performerByURL`, `performerByName`, `performerByFragment` — performer pages
  and name lookup over the model sitemap index.
- `galleryByURL`, `galleryByFragment` — member photo albums under `/album/<id>`
  and album title lookup.

Scene metadata includes title, canonical URL, date, rounded runtime, artwork,
description, performers with profile URLs, and normalised categories and tags.
Performer metadata includes name, profile URL, image and biography. Gallery
metadata includes album title, URL, date, description, cover image and tags.

## Site fields and limitations

- The site does not expose a studio or channel field, so scenes have no studio.
- Performer records expose a name, slug, photo and biography, but no aliases,
  gender, birthdate, measurements, height, weight or body-art fields.
- Model name search uses `/sitemap/0.xml` because `/api/models` has no search
  parameter; matched slugs are then read from `/api/models/<slug>`.
- Photo albums are member uploads: their uploader is a site member, not a
  performer, and there is no public image page action.
- Media is free. Newer records return a direct MP4 URL from the API; older
  records point at the embedded player, whose page contains the direct CDN MP4.

## Trigger words

The manifest `metadata.trigger_words` carries `BdsmVilla` and `Bdsm Villa` for
Scrape Orchestrator's Keyword Triggers.

## Index discovery

`bdsmvilla_scraper.py --index` reads the latest scenes from `/api/videos` and
prints scene URLs and titles.

## Standalone CLI

```sh
python3 bdsmvilla_scraper.py scene 'https://bdsmvilla.com/video/<id>/<slug>'
python3 bdsmvilla_scraper.py search '<scene title>'
python3 bdsmvilla_scraper.py model 'https://bdsmvilla.com/models/<slug>'
python3 bdsmvilla_scraper.py models '<performer name>'
python3 bdsmvilla_scraper.py gallery 'https://bdsmvilla.com/album/<id>'
python3 bdsmvilla_scraper.py galleries '<album title>'
python3 bdsmvilla_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON fragments in the shape Stash accepts.

## Proxy

Proxy order: `--proxy`, `BDSMVILLA_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. Proxied requests use `curl` and support HTTP(S) and SOCKS proxies.
No credentials or endpoints are hard-coded.

## Downloading with yt-dlp

The plugin resolves `/api/videos/<id>` first, using the direct `mp4` URL when
present and otherwise reading the `<source>` URL from the embedded player. It
also accepts `bdsmstreak.com/embed/<id>` URLs directly.

```sh
python3 tools/run_ytdlp.py --simulate --dump-single-json \
  'https://bdsmvilla.com/video/<id>/<slug>'
```

## Tests

```sh
python3 -m pytest scrapers/bdsmvilla/tests -q
```

The tests use recorded JSON and embed fixtures and never touch the network.

BdsmVilla is an adult site (18+). Respect its terms of service and avoid
aggressive request rates.

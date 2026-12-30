# hcBDSM scraper

Scene and performer metadata, a local yt-dlp extractor and a Stash script
scraper for **hcbdsm.com**.

## Contents

| Path | Purpose |
| --- | --- |
| `hcbdsm.yml` | Stash script scraper definition. |
| `hcbdsm_scraper.py` | Site parser, HTTP/proxy handling and `--stash` CLI. |
| `yt_dlp_plugins/extractor/hcbdsm.py` | yt-dlp plugin (`HCBDSMIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, action and extractor tests with recorded fixtures. |

## Community check

No covering community scraper was found in the installed community scraper
tree, the local community backup or the disabled packages.

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>/` and `/embed/<id>/` pages.
- `sceneByName` — title search through the site API, returning each result
  card's thumbnail for Scrape Orchestrator candidates.
- `sceneByFragment` and `sceneByQueryFragment` — URL, title or downloader
  filename lookup, with stopword and punctuation retries for the site's
  search.
- `performerByURL` — `/models/<slug>/` profiles.
- `performerByName` and `performerByFragment` — direct slug lookup with a
  paginated `/models/` index fallback.

The public `/api/videos/<id>` endpoint supplies the scene title, code,
summary, publish date, runtime, poster, direct MP4 URL, categories, tags,
models and an optional site/studio (many aggregated scenes have no site).
Performer profiles expose a schema.org `Person` block, the full biography and
a portrait. The site has no performer measurements, aliases or birthdate, so
those fields are left empty.

Episode photo albums on `/photos/` are community-member uploads requiring an
account and are empty for anonymous requests; no gallery or image actions are
shipped. A video's optional site page is returned as the scene studio, but the
site does not expose series/movie pages, so no group action is shipped.

## yt-dlp

`HCBDSMIE` claims `/video/<id>` and `/embed/<id>` URLs, calls
`/api/videos/<id>` once and returns the site's direct MP4 source with the
scene metadata. The bundled generic extractor would otherwise treat the page's
recommendation cards as a 15-entry playlist, so the dedicated plugin keeps
downloads on the requested scene.

```sh
python3 tools/run_ytdlp.py --simulate --dump-single-json \
  'https://hcbdsm.com/video/<id>/<slug>/'
```

## Proxy

Proxy order: `HCBDSM_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY`
(upper or lower case). No proxy address or credential is hard-coded. The
scraper uses the shared `xscrape_common` browser-impersonating HTTP helper.

## Index discovery

`hcbdsm_scraper.py --index` reads the latest scenes from
`/api/videos?sort=newest`. `--index-kind performer` lists the model cards on
`/models/`.

## Tests

```sh
python3 -m pytest scrapers/hcbdsm/tests -q
```

hcBDSM is an adult site (18+). Respect its terms of service.

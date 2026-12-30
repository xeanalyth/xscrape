# Sweet Pornstars scraper

Stash metadata scraper for **sweet-pornstars.com**, an index of pornstar scene
photo galleries from third-party studios. The package is metadata-only; the
site does not host its own video stream, so no yt-dlp extractor is shipped.

## Files

| File | Purpose |
| --- | --- |
| `sweet-pornstars.yml` | Stash script scraper definition. |
| `sweet-pornstars_scraper.py` | Site parser, standalone CLI and `--stash` script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser/CLI tests and recorded JSON fixtures. |

## Community check

No covering community scraper was found in the installed community scraper
tree, the local community backup or the upstream collection.

## Stash actions

Scene and gallery URLs share the site's `/<model-slug>/<scene-slug>/` shape;
performer URLs are `/<model-slug>/` for female performers and
`/actors/<actor-slug>/` for male performers.

- `sceneByURL`, `sceneByName`, `sceneByFragment` and
  `sceneByQueryFragment` — scene metadata from the site JSON API, including
  title, code, date, studio, performers, tags and embedded poster artwork.
- `galleryByURL` and `galleryByFragment` — gallery metadata from the same
  record (without the scene poster field).
- `performerByURL`, `performerByName` and `performerByFragment` — model and
  actor profiles with canonical profile URL, social URLs, country, ethnicity
  and embedded profile artwork.

Scene search returns each scene card's thumbnail URL so Scrape Orchestrator
title-search candidates show artwork instead of blank thumbnails. Search
results are lightweight and keep remote image URLs; final object lookups
embed artwork as data URIs through the shared image helper.

The site serves a JavaScript application shell over its JSON API:

- `GET /api/scene/<model-slug>/<scene-slug>/` — scene/gallery detail
- `GET /api/search/scenes/?q=<query>` — scene title search
- `GET /api/filter/scenes/?o=-date_added&page=1` — latest scenes index
- `GET /api/model/<slug>/` — female performer profile
- `GET /api/actor/<slug>/` — male performer profile
- `GET /api/search/models/?q=<query>` and
  `GET /api/filter/actors/?o=-date_added&q=<query>` — performer search

The site has no separate description/bio field. When a scene exposes an
original `scene_title` different from its display title, it is returned as
details text prefixed with `Original title:`. Scene dates prefer
`release_date` and fall back to `date_added`; performer profiles do not expose
birthdate, physical measurements or avatars for male actors.

## Index discovery

`sweet-pornstars_scraper.py --index` reads the latest scenes from the site JSON
API rather than the JavaScript shell, and `--index-kind performer` lists
recently added model profiles. The manifest `metadata.index_url` points at the
public scenes listing.

## Proxy

Proxy order: `SWEET_PORNSTARS_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` and
`ALL_PROXY` (upper or lower case). Requests use browser impersonation through
`curl_cffi` when available and fall back to `curl`/`urllib`. No proxy address
or credential is hard-coded.

## Standalone CLI

```sh
python3 sweet-pornstars_scraper.py scene \
  'https://sweet-pornstars.com/<model-slug>/<scene-slug>/'
python3 sweet-pornstars_scraper.py gallery \
  'https://sweet-pornstars.com/<model-slug>/<scene-slug>/'
python3 sweet-pornstars_scraper.py search '<scene title>'
python3 sweet-pornstars_scraper.py performer \
  'https://sweet-pornstars.com/<model-slug>/'
python3 sweet-pornstars_scraper.py performer \
  'https://sweet-pornstars.com/actors/<actor-slug>/'
python3 sweet-pornstars_scraper.py performers '<performer name>'
python3 sweet-pornstars_scraper.py batch urls.txt --out results.jsonl
```

The Stash protocol uses the explicit `--stash <camelCaseOperation>` form and
reads a JSON fragment from stdin.

## Tests

```sh
python3 -m pytest scrapers/sweet-pornstars/tests -q
```

Sweet Pornstars is an adult site (18+). Respect its terms of service.

# Cum Eating Cuckolds scraper

Metadata scrapers for [Stash](https://stashapp.cc) for
**cumeatingcuckolds.com** tour scenes and performers.

The site exposes legacy clip/movie pages under `/fhgs/flash/` and
`/fhgs/movies/`, current update pages under `/tour/updates/<id>`, and model
profiles under `/tour/models/<id>`. Scene pages carry a schema.org
`VideoObject` block plus the visible description and a free trailer; the full
scenes are members-only.

## Actions

- `sceneByURL` for `/fhgs/flash/`, `/fhgs/movies/` and `/tour/updates/<id>`.
- `performerByURL` for `/tour/models/<id>`.
- `performerByName` and `performerByFragment` using the alphabetical model
  listing.

The tour has no title search, so `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment` are not provided.

## Settings

Requests honour `CUMEATINGCUCKOLDS_PROXY`, then
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper or lower case), with `NO_PROXY`
honoured. Pass `--proxy` to override for one run.

## CLI

```bash
python3 cumeatingcuckolds_scraper.py scene '<scene-url>'
python3 cumeatingcuckolds_scraper.py performer '<performer-url>'
python3 cumeatingcuckolds_scraper.py performers 'Ashley Stone'
```

## Tests

```bash
python -m pytest scrapers/cumeatingcuckolds/tests -q
```

## Limitations

Full scenes are paid or members-only, so the package is metadata-only and
ships no yt-dlp extractor. The tour has no text search, so scene title and
filename lookups are not available.

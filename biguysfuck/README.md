# Bi Guys Fuck scraper

Local BiGuysFuck JSON scraper.

## Fixes

- Removed the yearless `dateRelease` field from search results, which caused
  repeated `parseDate: Jan 02 2006` warnings.
- `sceneByQueryFragment` now searches by title instead of leaving a literal
  `{url}` in the query when Stash calls it without a URL.

## Performer actions

`performerByURL`, `performerByName` and `performerByFragment` are handled by
`../_xscrape_shared/hgf_network_scraper.py`, which reads the shared
HotGuysFuck-network model pages and model search API. The YAML passes
`--site biguysfuck`.

## yt-dlp extractor

`yt_dlp_plugins/extractor/biguysfuck.py` adds a local yt-dlp extractor for
`https://www.biguysfuck.com/video/<slug>` scene pages. It calls the public
`api.hotguysfuck.com/api/video` endpoint with the network `SITE: 5` header and
returns the title, id, description, duration, release date, thumbnail, cast,
tags and the trailer HLS stream (plus any member streams present).

```sh
yt-dlp 'https://www.biguysfuck.com/video/<slug>'
```

The extractor is scene-focused; model pages stay with the Stash scraper.
Offline tests live in `tests/test_biguysfuck_yt_dlp.py`.

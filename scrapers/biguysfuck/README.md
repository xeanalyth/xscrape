# Bi Guys Fuck scraper

Local BiGuysFuck JSON scraper.

## Fixes

- Search results omit the yearless `dateRelease` field, which caused repeated
  `parseDate: Jan 02 2006` warnings.
- `sceneByQueryFragment` searches by title instead of leaving a literal `{url}`
  in the query when Stash calls it without a URL.

## Actions

All scene and performer actions are handled by the local
`biguysfuck_scraper.py`, which delegates to the shared HotGuysFuck-network runtime
(`../_xscrape_shared/hgf_network_scraper.py`) and fixes the catalogue to
Big Guys Fuck. It also exposes the shared `--index` CLI:

```sh
python3 biguysfuck_scraper.py --index
python3 biguysfuck_scraper.py --index 'https://www.biguysfuck.com/'
```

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

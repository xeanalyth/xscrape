# Bi Guys Fuck scraper

Local BiGuysFuck JSON scraper.

## Fixes

- Search results omit the yearless `dateRelease` field, which caused repeated
  `parseDate: Jan 02 2006` warnings.
- `sceneByQueryFragment` searches by title instead of leaving a literal `{url}`
  in the query when Stash calls it without a URL.

## Actions

All scene and performer actions are handled by the local
`biguysfuck_scraper.py`, which delegates to the shared Blurred Media network
runtime (`../_xscrape_shared/hgf_network_scraper.py`) and fixes the catalogue
to Big Guys Fuck. The runtime covers all five Blurred Media brands
(HotGuysFuck, GayHoopla, SugarDaddyPorn, BiGuysFuck and HotGuysHouse), each
with its own package and network `SITE` header. It also exposes the shared
`--index` CLI:

```sh
python3 biguysfuck_scraper.py --index
python3 biguysfuck_scraper.py --index 'https://www.biguysfuck.com/'
```

## Trigger words

The manifest `metadata.trigger_words` list contains `["BiGuysFuck",
"Bi Guys Fuck"]` as the default filename keywords for Scrape Orchestrator's
Keyword Triggers. See `docs/TRIGGER-WORDS.md` for the manifest contract used by
Orchestrator.

## Media

Full scenes are members-only and the public media is only a short trailer, so
this package is metadata-only and ships no yt-dlp extractor.

Offline tests live in `tests/test_biguysfuck_stash.py`.

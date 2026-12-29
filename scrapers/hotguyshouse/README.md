# HotGuysHouse scraper

Local HotGuysHouse metadata scraper for `https://www.hotguyshouse.com/`.

## Community check

No covering community scraper was found in the installed community tree or
`.community-backup` (the installed `HotHouse` community package covers the
unrelated `hothouse.com`).

## Actions

All scene and performer actions are handled by the local
`hotguyshouse_scraper.py`, which delegates to the shared Blurred Media network
runtime (`../_xscrape_shared/hgf_network_scraper.py`) with the network `SITE`
header set to `9`. The package supports `sceneByURL`, `sceneByName`,
`sceneByFragment`, `sceneByQueryFragment`, `performerByURL`, `performerByName`
and `performerByFragment`.

Scene lookups return the title, code, date, description, artwork, URL,
duration, tags, performers and the Hot Guys House studio. Model pages return
the name, URL, image, biography, gender, height, weight and country. Search
results omit the yearless `dateRelease` field, and a chosen result is fetched as
a full scene record.

The site root redirects to its live-camera page, so the manifest uses
`https://www.hotguyshouse.com/videos` for index discovery. It also exposes the
shared `--index` CLI:

```sh
python3 hotguyshouse_scraper.py --index
python3 hotguyshouse_scraper.py --index 'https://www.hotguyshouse.com/videos'
```

## Trigger words

The manifest `metadata.trigger_words` list contains `["HotGuysHouse",
"Hot Guys House"]` as the default filename keywords for Scrape Orchestrator's
Keyword Triggers. See `docs/TRIGGER-WORDS.md` for the manifest contract.

## Media

Full scenes are members-only and the public media is only a short trailer, so
this package is metadata-only and ships no yt-dlp extractor.

## Proxy

The shared runtime honours `HOTGUYSHOUSE_PROXY`, `HOTGUYSFUCK_PROXY`, then the
standard `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` variables in upper or
lower case. No proxy credentials are stored in the package.

Offline tests live in `tests/test_hotguyshouse_stash.py`.

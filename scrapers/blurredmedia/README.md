# Blurred Media scraper

Master Stash scraper for the Blurred Media network: HotGuysFuck
(`hotguysfuck.com`), GayHoopla (`gayhoopla.com`), SugarDaddyPorn
(`sugardaddyporn.com`), BiGuysFuck (`biguysfuck.com`) and HotGuysHouse
(`hotguyshouse.com`).

## Contents

| Path | Purpose |
| --- | --- |
| `blurredmedia.yml` | Stash script-scraper definition covering all five brands. |
| `blurredmedia_scraper.py` | Network API/Next.js parser, `--stash` and standalone CLI. |
| `manifest` | Stash package manifest (`category: network`). |
| `tests/` | Offline parser, routing, search and CLI tests. |

## Network coverage

All five sites are front ends for `api.hotguysfuck.com` with a network `SITE`
header:

| Brand | Host | `SITE` | Studio |
| --- | --- | --- | --- |
| HotGuysFuck | `hotguysfuck.com` | `2` | Hot Guys Fuck |
| GayHoopla | `gayhoopla.com` | `1` | Gay Hoopla |
| SugarDaddyPorn | `sugardaddyporn.com` | `4` | Sugar Daddy Porn |
| BiGuysFuck | `biguysfuck.com` | `5` | Bi Guys Fuck |
| HotGuysHouse | `hotguyshouse.com` | `9` | Hot Guys House |

This package replaces the individual `hotguysfuck`, `gayhoopla`,
`sugardaddyporn`, `biguysfuck` and `hotguyshouse` packages and the shared
`hgf_network_scraper.py` runtime. Page URLs carry the brand, so URL lookups
route to the matching catalogue and studio. Name and fragment searches query
all five catalogues, interleave and deduplicate results, and pick the best
title match (or use a brand hint when the filename names a site).

## Stash actions

* `sceneByURL` — `/video/<slug>` URLs on any of the five hosts.
* `sceneByName` — combined search across the five catalogues.
* `sceneByQueryFragment` — URL or title search; misses return `{}`.
* `sceneByFragment` — strips downloader noise and brand names, then searches
  and fetches the full scene record.
* `performerByURL` — `/model/<slug>` pages on any host (name, image, bio,
  gender, height, weight, country).
* `performerByName` — combined model search across the five catalogues.
* `performerByFragment` — selected model URL or name lookup.

Search results omit the yearless `dateRelease` field, which avoids Stash
`parseDate` warnings; selected scenes are fetched as full records with the ISO
release date, description, tags and performers.

## Community check

No active community scraper covered these hosts in the installed community
tree. Historical community copies for HotGuysFuck, BiGuysFuck and
SugarDaddyPorn are already quarantined under `.community-backup/`.

## Media

Full scenes are members-only and the public media is only a short trailer, so
this package is metadata-only and ships no yt-dlp extractor.

## Proxy

The scraper honours per-brand proxy variables (`HOTGUYSFUCK_PROXY`,
`GAYHOOPLA_PROXY`, `SUGARDADDYPORN_PROXY`, `BIGUYSFUCK_PROXY`,
`HOTGUYSHOUSE_PROXY`), then `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` (upper
or lower case). SOCKS proxies are normalised for `curl`. No proxy credentials
are stored in the package.

## CLI

```sh
python3 blurredmedia_scraper.py scene \
  'https://www.hotguysfuck.com/video/<slug>'
python3 blurredmedia_scraper.py search 'scene title'
python3 blurredmedia_scraper.py --site gayhoopla --index
python3 blurredmedia_scraper.py --index 'https://www.hotguyshouse.com/videos'
```

`--index` defaults to HotGuysFuck; pass `--site <brand>` or an explicit listing
URL for another brand (HotGuysHouse uses `/videos`, since its root opens live
cams). `--site` also limits name/slug lookups to one brand.

## Trigger words

The manifest `metadata.trigger_words` list contains the joined and spaced forms
of Blurred Media and all five brands for Scrape Orchestrator's Keyword
Triggers. See `docs/TRIGGER-WORDS.md` for the manifest contract.

## Tests

Offline tests live in `tests/test_blurredmedia_stash.py`.

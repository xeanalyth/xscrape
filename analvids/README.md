# AnalVids scraper

Metadata scrapers for [Stash](https://stashapp.cc) for the AnalVids network:

- **analvids.com**
- **pissvids.com**
- **bustyworld.com** (DDF Busty)

The three sites share a server-rendered video template and model pages. The
scraper reads the pages directly (no browser) and uses the site's
`/api/autocomplete/search` endpoint for title, code and performer lookup.

This package replaces the old community `AnalVids` scraper. Remove that
directory before enabling this one so Stash does not list two scrapers with the
same name.

## Files

| File | Purpose |
| --- | --- |
| `analvids.yml` | Stash script scraper. |
| `analvids_scraper.py` | Standalone CLI and Stash script scraper. |
| `yt_dlp_plugins/extractor/analvids.py` | yt-dlp plugin (`AnalVidsIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and extractor tests with HTML fixtures. |

## Supported operations

- `sceneByURL` — `/<host>/watch/<id>/<slug>`
- `sceneByName` — title search, up to five matching scenes
- `sceneByFragment` — scene edit **Scrape** button
- `sceneByQueryFragment` — scene query dialog and `scrapeSingleScene`
- `performerByURL` — `/<host>/model/<id>/<slug>`
- `performerByName` / `performerByFragment`

**Both fragment operations are declared deliberately.** Stash's
`scrapeSingleScene` (used by the query dialog and the Scrape Orchestrator) only
reads `sceneByQueryFragment`, while the scene Scrape button uses
`sceneByFragment`. `listScrapers` reports either one as `FRAGMENT`, so a
scraper that declares only `sceneByFragment` fails with
`scraper operation not supported`.

## Scene fields

- Title from the player heading, with the trailing production code split out
  (`GP3561`, `DTW3235`, `SZ239`, including spaced forms such as `Dtw 3128`)
- Code, release date, description, studio, poster
- All performers linked from the heading, including the `featuring` models
- Tags normalised through `xscrape_common.tags` (for example `bbc` → `BBC`)

BustyWorld scenes do not expose a studio in the page markup, so they use the
fixed studio `DDF Busty`, matching the site's own branding.

## Performer fields

Name, URL, gender, country, aliases (`Also known as`) and portrait.

## yt-dlp

The pages expose direct MP4 sources for every available resolution, so the
extractor returns them as separate formats with a `Referer` header:

```bash
yt-dlp --simulate 'https://www.analvids.com/watch/5608727/...'
```

## Proxy

The script follows `ANALVIDS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/
`ALL_PROXY` (upper or lower case). Use `--proxy` for a one-off override. The
local Stash and getdown hosts should stay in `NO_PROXY`.

## CLI

```bash
python3 analvids_scraper.py scene 'https://www.analvids.com/watch/5608727/...'
python3 analvids_scraper.py search 'Handyman GP3561'
python3 analvids_scraper.py performer 'https://www.analvids.com/model/319211/cherry_kiss_ls'
python3 analvids_scraper.py performers 'Cherry Kiss'
python3 analvids_scraper.py batch urls.txt --out scenes.jsonl
```

Stash uses the explicit form:

```bash
python3 analvids_scraper.py --stash sceneByURL
```

with the JSON fragment on stdin.

## Tests

```bash
python3 -m pytest -q analvids/tests
```

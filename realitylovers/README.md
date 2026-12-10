# RealityLovers scraper

Metadata scraper for [Stash](https://stashapp.cc) for the RealityLovers
network:

- **realitylovers.com** — Reality Lovers
- **playgirlstories.com** — Play Girl Stories
- **tsvirtuallovers.com** — TS Virtual Lovers
- **wearecrazy.com** — We Are Crazy

The sites share a JSON API at `https://engine.<host>/content/`. Scene pages use
`/vd/<id>/...` and performer pages use `/girl/<id>/...`. No browser or login is
needed for the public catalogue.

This package replaces the community `RealityLovers` scraper. The community copy
is backed up under `.community-backup/` and must be removed from Stash's
scraper tree so the two do not share a name.

## Files

| File | Purpose |
| --- | --- |
| `realitylovers.yml` | Stash script scraper. |
| `realitylovers_scraper.py` | Standalone CLI and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline API fixture tests. |

## Supported operations

- `sceneByURL` — `/<host>/vd/<id>/<slug>`
- `sceneByName` — searches all four sites by title
- `sceneByFragment` — scene edit **Scrape** button
- `sceneByQueryFragment` — scene query dialog and `scrapeSingleScene`
- `performerByURL` — `/<host>/girl/<id>/<slug>`
- `performerByName` — searches all four sites' actor catalogue
- `performerByFragment` — performer edit **Scrape** button

Both fragment operations are declared deliberately. Stash's
`scrapeSingleScene` only reads `sceneByQueryFragment`, while the scene Scrape
button uses `sceneByFragment`. `listScrapers` reports either one as `FRAGMENT`,
so a scraper that declares only one fails with
`scraper operation not supported`.

A miss returns `{}`, not `null`. Stash 0.32 panics in `scrapeSingleScene` when
a script fragment scraper prints JSON `null`; the empty object avoids that.

## Scene fields

- Title with the trailing `VR` / `VR Porn` suffix removed
- Code (`contentId`), release date (`YYYY-MM-DD`), description and poster
- Studio from the source host; Play Girl Stories cross-links both
  `playgirlstories.com` and `realitylovers.com` URLs
- Performers with their `/girl/<id>/...` URLs
- Categories plus `Virtual Reality`; voyeur scenes also get `Non-POV` and
  `Voyeur`
- Tags normalised through `xscrape_common.tags`

## Performer fields

Name, URL, gender (`Transgender Female` on TS Virtual Lovers), birthdate,
country, measurements, height, weight, biography, categories, social links and
the widest portrait screenshot.

## Search behaviour

Scene and performer searches query all four domains in parallel. Titles
returned by the search API keep their lightweight feed fields; a full detail
call is made for the best match.

## Proxy

The script follows `REALITYLOVERS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/
`ALL_PROXY` (upper or lower case). Use `--proxy` for a one-off override. The
local Stash and getdown hosts should stay in `NO_PROXY`.

## CLI

```bash
python3 realitylovers_scraper.py scene 'https://realitylovers.com/vd/183643070/Perfect-Together/'
python3 realitylovers_scraper.py search 'Perfect Together'
python3 realitylovers_scraper.py performer 'https://realitylovers.com/girl/183633441/Erika-Heiss'
python3 realitylovers_scraper.py performers 'Erika Heiss'
python3 realitylovers_scraper.py batch urls.txt --out scenes.jsonl
```

Stash uses the explicit form:

```bash
python3 realitylovers_scraper.py --stash sceneByURL
```

with the JSON fragment on stdin.

## Tests

```bash
python3 -m pytest -q realitylovers/tests
```

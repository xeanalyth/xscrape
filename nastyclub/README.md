# Nasty Club scraper

Metadata scraper for [Stash](https://stashapp.cc) for the Nasty Club network:

- **nastyclub.com** / **nasty.club** (network hub)
- **bangvan.com**
- **cuckold.xxx**
- **homemade.xxx**
- **mature.club**
- **pickup.club**

The sites render the same scene template and expose a public per-channel
`/api/feed` CSV. The hub feed lists every scene; each channel feed lists only
its own scenes, which is how the scraper resolves the studio. A scene page
fallback covers scenes that have already dropped out of the feed.

This package replaces the community `NastyClub` scraper. The community copy is
backed up under `.community-backup/` and must be removed from Stash's scraper
tree so the two do not share a name.

## Files

| File | Purpose |
| --- | --- |
| `nastyclub.yml` | Stash script scraper. |
| `nastyclub_scraper.py` | Standalone CLI and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline feed and page parser tests. |

## Supported operations

- `sceneByURL` — `/<host>/video/<slug>` on any of the seven domains
- `sceneByName` — feed title search, up to ten matches
- `sceneByFragment` — scene edit **Scrape** button
- `sceneByQueryFragment` — scene query dialog and `scrapeSingleScene`

Both fragment operations are declared deliberately. Stash's
`scrapeSingleScene` only reads `sceneByQueryFragment`, while the scene Scrape
button uses `sceneByFragment`. `listScrapers` reports either one as `FRAGMENT`,
so a scraper that declares only one fails with
`scraper operation not supported`.

A miss returns `{}`, not `null`. Stash 0.32 panics in `scrapeSingleScene` when
a script fragment scraper prints JSON `null`; the empty object avoids that.

## Scene fields

- Title, description, release date, duration, poster and tags from the feed
- Studio and its `Nasty Club` parent, resolved from the owning channel feed
- Performers split from the feed's comma-separated list
- Tags normalised through `xscrape_common.tags` (for example `big_ass` →
  `Big Ass`, `pov` → `POV`)

The page fallback provides title, description, poster, performers and
categories. It cannot recover the channel, release date or duration when the
scene is absent from every feed.

There are no performer actions. The public pages list performer names only;
model profiles live behind the members area, so there is no URL to scrape.

## Why every channel feed is fetched

A scene URL's host does not identify the channel: every domain renders every
scene. The target id appears in exactly one channel feed, so the scraper reads
the five channel feeds in parallel and caches them for the process lifetime.
The hub feed is used for URL lookup and title search.

## Proxy

The script follows `NASTYCLUB_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/
`ALL_PROXY` (upper or lower case). Use `--proxy` for a one-off override. The
local Stash and getdown hosts should stay in `NO_PROXY`.

## CLI

```bash
python3 nastyclub_scraper.py scene 'https://bangvan.com/video/...'
python3 nastyclub_scraper.py search 'Busty German MILF'
python3 nastyclub_scraper.py batch urls.txt --out scenes.jsonl
```

Stash uses the explicit form:

```bash
python3 nastyclub_scraper.py --stash sceneByURL
```

with the JSON fragment on stdin.

## Tests

```bash
python3 -m pytest -q nastyclub/tests
```

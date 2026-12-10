# XVideos Stash scraper

Metadata scraper for [Stash](https://stashapp.cc) for **xvideos.com** scenes and
performers, plus a standalone Python CLI.

XVideos is server-rendered HTML. Scene data comes from the page's schema.org
`VideoObject` JSON-LD block, the `window.xv.conf` JavaScript object (which
carries the performer and tag lists) and the visible metadata rows. Performer
pages expose their profile fields under `#pinfo-*`. No browser, Chrome driver
or CDP is required.

## Files

| File | Purpose |
| --- | --- |
| `xvideos.yml` | Stash scraper definition (script action for every query type). |
| `xvideos_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/test_xvideos_stash.py` | Offline tests for parsing and every Stash action. |
| `tests/fixtures/` | Recorded scene, search and performer pages. |

Install `xvideos.yml` and `xvideos_scraper.py` **together** in Stash's scrapers
directory (`~/.stash/scrapers/`, or the host directory mounted at
`/root/.stash/scrapers/` in Docker). If you keep the script elsewhere, change
the `script:` paths in the YAML to an absolute path.

## Actions

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes a video page. Accepts `/video.<id>`, `/video<id>`, `/embedframe/<id>` and the `xvideos.es` / `xvideos2.com` mirrors. |
| `sceneByName` | Searches `/?k=<query>` and returns selectable scene results. |
| `sceneByQueryFragment` | Scrapes the URL chosen from the search results. |
| `sceneByFragment` | Extracts an id from downloader file names (`[ahltct2658]`, `ahltct2658_Title`) or searches by title, then fetches the full page. |
| `performerByURL` | Scrapes `/models/<slug>` and `/profiles/<slug>` pages (profiles canonicalise to `/models/`). |
| `performerByName` | Searches `/?k=<query>` for the model card at the top of the results. |
| `performerByFragment` | Scrapes a performer URL, or searches by name when no URL is present. |

## Fields

Scenes: title, details, date, image, URL, studio (the uploader/channel),
performers (from `video_models`), tags and duration.

Performers: name, URL, image, aliases, gender, country and a details summary
(gender, age, country, city, sign-up date).

## Fields not available

- XVideos exposes an age, not a birthdate, so `birthdate` is not set.
- The public model page has no height, weight, measurements, ethnicity or hair
  colour fields. These are intentionally left empty rather than guessed.
- The scene "details" text is usually the same as the title because XVideos does
  not publish a separate description for most videos.
- `xvideos.red` is listed as an accepted host for URL matching, but premium
  content may require a subscription; only public metadata is scraped.

## Standalone CLI

```bash
# Scene from URL or id
python3 xvideos_scraper.py scene 'https://www.xvideos.com/video.ahltct2658/x'
python3 xvideos_scraper.py scene ahltct2658

# Search by title
python3 xvideos_scraper.py search 'Nomi Melone'

# Performer from URL or slug, or search by name
python3 xvideos_scraper.py performer 'https://www.xvideos.com/models/nomi-melone'
python3 xvideos_scraper.py performer nomi-melone
python3 xvideos_scraper.py performers nomi

# Many scenes: one URL/id per line, write JSONL
python3 xvideos_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `--stash <action>` reads a JSON fragment on stdin and
writes JSON on stdout, which is how Stash invokes the script.

### Proxy

If XVideos is blocked, set `XVIDEOS_PROXY`, or the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables. `NO_PROXY`/`no_proxy` is
honoured for environment-derived proxies.

The provided Stash container reaches the internet through a SOCKS5 proxy and
does not contain `curl`. This script includes a small RFC 1928/1929 SOCKS5
client (with username/password auth and redirect following), so it works in
that container without extra packages. When `curl` is present it is used for
proxied requests instead, and HTTP(S) proxies go through `urllib`.

## Tests

```bash
python3 -m pytest xvideos/tests -q
```

The tests are offline and cover scene/search/performer parsing, URL and
file-name handling, every Stash action and the existing yt-dlp plugin suite.

## Limitations

- XVideos markup and player metadata change without notice; the parser falls
  back between JSON-LD, Open Graph and visible rows.
- Numeric legacy ids are handled, but XVideos may redirect some old numeric
  ids to a verification page rather than the original scene.
- `xvideos.red` premium pages are matched by the yt-dlp extractor. Without RED
  member cookies the player returns HTTP 403, and that membership message is
  passed back to the caller instead of a generic unsupported/no-formats error.
- Search relevance is controlled by XVideos; filename searches use exact, then
  prefix, then first-result matching.
- XVideos is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

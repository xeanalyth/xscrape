# Bang scraper

Stash metadata scraper for **bang.com**, **bangpremium.com** and **yngr.com**.

The three domains share one server-rendered catalogue. Scene and gallery pages
expose OpenGraph tags and a schema.org JSON-LD block; performer pages expose a
`ProfilePage` JSON-LD `Person`; DVD pages expose a schema.org `Movie`.

## Files

| File | Purpose |
| --- | --- |
| `bang.yml` | Stash script scraper definition. |
| `bang_scraper.py` | Scene, performer, group, gallery, search and CLI logic. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and package wiring tests. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>` pages.
- `sceneByName` — `/search?term=<query>` results, hydrated from the scene
  pages so title searches return details, tags, performers, studio and the
  movie link instead of only the search-card fields.
- `sceneByQueryFragment` — selected scene URL, or a title/filename search.
- `sceneByFragment` — downloader filename/title search.
- `performerByURL` — `/pornstar/<id>/<slug>` profiles (name, image, ethnicity,
  hair/eye colour and country when shown).
- `performerByName` — `/pornstars?term=<query>` results.
- `performerByFragment` — selected performer URL or a name search.
- `groupByURL` — `/dvd/<id>/<slug>` movie pages (name, synopsis, date,
  duration, tags, studio, front and back covers).
- `galleryByURL` — `/photos/<id>/<slug>` photo sets.
- `galleryByFragment` — selected gallery URL, or a gallery title search at
  `/photos?term=<query>`.

The old community scraper searched `/videos?term=`, which now answers with a
Cloudflare 403. The current search endpoint is `/search?term=` for scenes and
`/pornstars?term=` / `/photos?term=` for performers and galleries. Search
cards omit tags and descriptions, so scene name searches fetch the result
pages (up to twelve, four at a time) and keep the card fields as fallback when
a page cannot be fetched.

## Media

The full videos are members-only: scene pages link to `/get-access?videoId=`
and expose only an MP4 preview clip in JSON-LD. This package is Stash-only and
ships no yt-dlp extractor.

## Proxy

Proxy order: `--proxy`, `BANG_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/
`ALL_PROXY` (upper or lower case). `curl` handles HTTP(S) and SOCKS proxies.

## Tests

```sh
python3 -m pytest scrapers/bang/tests -q
```

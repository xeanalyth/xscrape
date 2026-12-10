# Aloha Tube package

Stash scene scraper and yt-dlp redirect extractor for **alohatube.com**.

## What Alohatube actually is

Alohatube is an index/aggregator, not a video host. Every card links to:

```
https://www.alohatube.com/ktm/view.cgi?gid=<id>&u=<destination>
```

That URL returns an HTTP 302 to a partner site such as 3Movs, VideoTxxx,
Xfeed, HClips or Fapnado. There is no Alohatube-owned per-video page. The card
itself exposes the title, thumbnail, duration and destination, which is what
this package scraper uses.

## Features

* `sceneByURL`: resolves a `/ktm/view.cgi` link, finds the matching card
  (ignoring tracking parameters such as `site_id`, `promo` and `utm_*`) and
  returns the card metadata. If the card has rotated out of the listing, it
  falls back to the destination page's OpenGraph metadata.
* `sceneByName` / `sceneByQueryFragment` / `sceneByFragment`: searches
  Alohatube and parses scene cards. Scene URLs stay as the Alohatube redirect
  links so re-scraping remains possible.
* The scene `code` is the Alohatube card id (`data-video`).
* The studio name is derived from the destination host (for example
  `3movs.com` → `3Movs`). It is the source site shown on the card, not an
  Alohatube-owned studio.
* yt-dlp plugin: reads the `u` parameter and returns a `url_result` so yt-dlp
  delegates to the partner site's own extractor. Direct media destinations are
  returned as a normal format. Alohatube hosts no media itself.

Alohatube does not publish performer pages, so this package is scene-only.

## Layout

```
alohatube/
├── alohatube.yml
├── alohatube_scraper.py
├── manifest
├── yt_dlp_plugins/extractor/alohatube.py
└── tests/
    ├── fixtures/scene_list.html
    ├── test_alohatube_stash.py
    └── test_alohatube_ytdlp.py
```

## Requirements

* Python 3.9+
* `yt-dlp` for the optional extractor

No third-party Python packages are required for the Stash scraper.

## Proxy

Proxy support follows the environment Stash runs in: `ALOHATUBE_PROXY` (or
`--proxy`) overrides, then the standard `HTTPS_PROXY` / `HTTP_PROXY` /
`ALL_PROXY` variables, upper or lower case. SOCKS proxies are supported through
`curl`. Alohatube is reachable directly from the development host; the proxy is
optional.

## CLI

```bash
python3 alohatube_scraper.py search "skinny big tits stepsister"
python3 alohatube_scraper.py decode 'https://www.alohatube.com/ktm/view.cgi?gid=240255123&u=https://www.3movs.com/videos/469730/...'
python3 alohatube_scraper.py scene 'https://www.alohatube.com/ktm/view.cgi?gid=240255123&u=https://www.3movs.com/videos/469730/...'
python3 alohatube_scraper.py batch urls.txt --out scenes.jsonl
```

Stash mode reads one JSON fragment from stdin and writes one JSON fragment (or
array) to stdout:

```bash
echo '{"url":"https://www.alohatube.com/ktm/view.cgi?gid=240255123&u=..."}' \
  | python3 alohatube_scraper.py --stash sceneByURL
```

## Tests

```bash
python3 -m pytest alohatube/tests -q
```

The fixtures are real card markup captured from Alohatube on 2026-12-06. The
test suite does not use live network access.

## Live verification (2026-12-06)

* `/new/` listing: cards parsed with title, thumbnail, duration, card id and
  destination URL.
* `/top/?q=...` search: card parsing works.
* `/ktm/view.cgi` link: HTTP 302 to the destination; `sceneByURL` resolved the
  exact card when present and the destination metadata when it was not.
* Direct media destinations are handled by the yt-dlp plugin; non-media
  destinations are delegated to the partner extractor.

## Limitations

* Alohatube has no scene detail page, so metadata is limited to what the card
  and destination page expose. Performers and tags are not published.
* Cards rotate out of the listing quickly; `sceneByURL` falls back to the
  destination page but may then only have title/image/duration.
* The source studio name is inferred from the destination hostname.

## Performer catalogue

None. `/pornstar.html`, `/new/pornstar` and `/top/<n>/pornstar` are video tag
listings, not performer profiles. Cards link through `/ktm/view.cgi` to partner
sites, so there is no stable Alohatube performer route to scrape.

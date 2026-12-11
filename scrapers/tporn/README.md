# TPorn package

Stash scene/performer scraper and yt-dlp extractor for **tporn.xxx**.

## What TPorn is

TPorn is an aggregator. Video pages are server-rendered and expose a
schema.org `VideoObject` block with the title, description, date, duration,
thumbnail and embed URL. The actual player is an embed from a partner site
(for example VideoPornL), so TPorn hosts no media itself.

## Features

* `sceneByURL`: parses the video page: title, code, details, date, duration,
  thumbnail, source studio (falling back to the hosting site when the page has
  no source row), categories and any performer links.
* `sceneByName` / `sceneByQueryFragment` / `sceneByFragment`: searches TPorn
  and parses result cards. The best match is then read from its video page, so
  filename and title lookups still return tags, performers, studio, date and
  details instead of only the search card.
* `performerByURL` / `performerByName` / `performerByFragment`: parses
  `/pornstars/<slug>/...` pages.
* yt-dlp plugin: reads the page's `embedUrl` and delegates the partner embed
  to yt-dlp. Direct media embeds are returned as normal formats. A `ManysexIE`
  extractor in the same plugin handles `manysex.tube` / `manysex.com` /
  `videomanysex.com` embeds (metadata API plus base164-obfuscated media paths).

## Layout

```
tporn/
├── tporn.yml
├── tporn_scraper.py
├── manifest
├── yt_dlp_plugins/extractor/tporn.py
└── tests/
    ├── fixtures/
    │   ├── video.html
    │   ├── search.html
    │   └── model.html
    ├── test_tporn_stash.py
    └── test_tporn_ytdlp.py
```

## Requirements

* Python 3.9+
* `yt-dlp` for the optional extractor

No third-party Python packages are required for the Stash scraper.

## Proxy

Proxy support follows the environment Stash runs in: `TPORN_PROXY` (or
`--proxy`) overrides, then the standard `HTTPS_PROXY` / `HTTP_PROXY` /
`ALL_PROXY` variables, upper or lower case. SOCKS proxies are supported through
`curl`. TPorn is reachable directly from the development host.

## CLI

```bash
python3 tporn_scraper.py scene 'https://tporn.xxx/en/video/<id>/...'
python3 tporn_scraper.py search "deliverance hot wife"
python3 tporn_scraper.py model 'https://tporn.xxx/en/pornstars/<name>/popular-now/1/'
python3 tporn_scraper.py models "Rocco Siffredi"
python3 tporn_scraper.py batch urls.txt --out scenes.jsonl
```

Stash mode reads one JSON fragment from stdin and writes one JSON fragment (or
array) to stdout:

```bash
echo '{"url":"https://tporn.xxx/en/video/<id>/..."}' \
  | python3 tporn_scraper.py --stash sceneByURL
```

## Tests

```bash
python3 -m pytest tporn/tests -q
```

Fixtures are real pages captured on 2026-12-07 and trimmed/copied without
network access.

## Limitations

* TPorn has no hosted media; the yt-dlp plugin resolves the partner embed and
  depends on a matching partner extractor (or a direct media URL).
* Model pages expose the name, canonical URL and description; no measurements
  or biography are published.
* Some scenes have no performer links, so `performers` may be empty.

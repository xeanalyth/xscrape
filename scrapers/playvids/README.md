# playvids.com scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **playvids.com**.

## Files

| File | Purpose |
| --- | --- |
| `playvids.yml` | Stash script scraper. |
| `playvids_scraper.py` | Standalone CLI and Stash script scraper. |
| `yt_dlp_plugins/extractor/playvids.py` | yt-dlp plugin (`PlayVidsIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `playvids.yml` and `playvids_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from the site's `/locale/<short-id>/<slug>`,
   `/<short-id>/<slug>`, `/v/<short-id>` or `/embed/<short-id>` shape, a
   performer from `/<locale>/pornstar/<slug>`, or search by title/filename.

Scene actions are `sceneByURL`, `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment`; performer actions are `performerByURL`,
`performerByName` and `performerByFragment`.

Scene pages provide the title, artwork, details paragraph when present, upload
date, duration, linked performers, related-channel studio and categories/tags.
User uploads link to an uploader profile rather than a channel, so they do not
set a studio. Performer profiles provide the name, canonical URL and artwork.
Final scene and performer lookups embed artwork as a data URI through the
scraper's own proxy-aware request path. Search results return each scene
card's thumbnail URL so Scrape Orchestrator can display candidate artwork.

## Install the yt-dlp plugin

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://www.playvids.com/<locale>/<short-id>/<slug>"
```

The plugin reads the direct MP4 renditions from the site's `/v-alt/<numeric-id>`
endpoint and keeps the page's HLS manifest as an alternative format. Requests
are sent with the page as the `Referer`.

### Upstream snapshot

This plugin replaces yt-dlp's bundled `PlayVidsIE` (yt-dlp 2026.12.12 at the
time of writing), which still looks for `<video data-id="…">` markup that the
site no longer renders, so downloads failed with `Unable to extract short video
ID`. The current page exposes the numeric video ID on the rating button and
serves the free MP4 renditions from `/v-alt/<id>`.

## Standalone CLI

```bash
python3 playvids_scraper.py scene \
  "https://www.playvids.com/<locale>/<short-id>/<slug>"
python3 playvids_scraper.py search "<scene title>"
python3 playvids_scraper.py performer \
  "https://www.playvids.com/<locale>/pornstar/<name>"
python3 playvids_scraper.py performers "<performer name>"
python3 playvids_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

Scene search is the site's `/videos?qry=<query>` listing; the scraper reads the
`itemVideo` result cards. Performer name lookup uses the header autocomplete
endpoint `/s/suggests-all?q=<query>&orientation=straight`, whose `stars` map
carries the performer name and profile URL.

## Proxy

Proxy order: `--proxy`, `PLAYVIDS_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured. `curl` handles
HTTP(S) and SOCKS proxies.

## Limitations

- Performer profiles expose only the display name, profile URL and avatar; the
  site does not show a biography, aliases or physical details on them.
- User uploads have an uploader username instead of a studio; only a linked
  channel is returned as the studio.
- The site's tag list includes some generated search-query labels (such as
  `hd porn`); they are returned with the normalised tag list.
- PlayVids is an adult site (18+). Respect its terms of service.

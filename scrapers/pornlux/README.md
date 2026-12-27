# PornLUX scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone
Python CLI/script scraper for **pornlux.com**.

PornLUX indexes free videos sourced from Pornhub and xHamster. Scene pages
live at `/video/<id>` and expose the title, thumbnail, performers, channel and
tags. Pornhub scenes embed `pornhub.com/embed/<key>` iframes; xHamster scenes
use either an `xh.video/embed/<id>` iframe or PornLUX's Playerjs player whose
`/videofile/<base64>` entries decode to the source video ID. Performer pages
live at `/pornstar/<slug>`, and the site's `POST /ajax/page_search/pm` JSON
endpoint provides performer name search.

## Files

| File | Purpose |
| --- | --- |
| `pornlux.yml` | Stash script scraper. |
| `pornlux_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/pornlux.py` | yt-dlp plugin (`PornLuxIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `pornlux.yml` and `pornlux_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/video/<id>` URLs or by title/filename. Scene metadata
includes the title, thumbnail, performers, channel (as the studio) and tags.
Title search uses the site's `/videos/<hyphen-slug>` listing and fetches the
best match's scene page so tags and performers are populated. Performers work
from `/pornstar/<slug>` and by name.

## CLI

```bash
python3 pornlux_scraper.py scene "https://pornlux.com/video/<id>"
python3 pornlux_scraper.py search "scene title"
python3 pornlux_scraper.py performer "Riley Reid"
python3 pornlux_scraper.py performers "Riley Reid"
python3 pornlux_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `PORNLUX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured.

## yt-dlp

The plugin (`PornLuxIE`) matches `/video/<id>` pages and delegates transparent
URL results to the bundled source extractors:

- Pornhub iframes (`pornhub.com/embed/<key>`) delegate to `PornHubIE`.
- xHamster iframes (`xh.video/embed/<id>`) and PornLUX's Playerjs
  `/videofile/<base64>` source tuples delegate to `XHamsterIE` via
  `https://xhamster.com/videos/<id>`.

```bash
yt-dlp "https://pornlux.com/video/<id>"
```

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded page fragments and tests never touch the network.

## Limitations

- PornLUX is an index rather than a video host; thumbnails come from its
  `t.porniux.com` CDN and media playback is resolved through the source site's
  extractor.
- Scene pages do not render duration or upload date. A still-available Pornhub
  embed is fetched best-effort to fill those fields; removed Pornhub embeds and
  xHamster scenes omit them.
- Performer pages expose only the name and canonical URL; the site does not
  render avatars or biographies. Channel links on scene pages populate the
  scene studio; there is no separate channel page lookup action.
- PornLUX is an adult site (18+). Respect its terms of service.

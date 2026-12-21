# peekvids.com scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **peekvids.com**.

## Files

| File | Purpose |
| --- | --- |
| `peekvids.yml` | Stash script scraper. |
| `peekvids_scraper.py` | Standalone CLI and Stash script scraper. |
| `yt_dlp_plugins/extractor/peekvids.py` | yt-dlp plugin (`PeekVidsIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `peekvids.yml` and `peekvids_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://www.peekvids.com/v/<slug>/<short-id>`, a
   pornstar from `https://www.peekvids.com/pornstar/<slug>`, or search by
   title/filename.

Scene actions are `sceneByURL`, `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment`; performer actions are `performerByURL`,
`performerByName` and `performerByFragment`.

Scene pages provide the title, artwork, description, upload date, duration,
the pornstar(s), the related channel (returned as the studio) and tags.
Performers provide a name and, when the profile has one, an image.

## Install the yt-dlp plugin

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://www.peekvids.com/v/<slug>/<short-id>"
```

The plugin reads the direct MP4s from the site's `/v-alt/<id>` endpoint (the
same source the page player falls back to) and keeps the page's HLS manifest
as an alternative format. Requests are sent with the page as the `Referer`.

### Upstream snapshot

This plugin replaces yt-dlp's bundled `PeekVidsIE`, which looks for
`<video data-id="…">` markup that the site no longer renders, so downloads
failed with `Unable to extract short video ID` (yt-dlp version at the time of
writing: 2026.11.21). The bundled extractor still handles playvids.com; this
plugin is deliberately limited to peekvids.com.

## Standalone CLI

```bash
python3 peekvids_scraper.py scene \
  "https://www.peekvids.com/v/<slug>/<short-id>"
python3 peekvids_scraper.py search "scene title"
python3 peekvids_scraper.py performer "Angela White"
python3 peekvids_scraper.py performer \
  "https://www.peekvids.com/pornstar/Angela-White"
python3 peekvids_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

Scene search is the site's own `/videos?qry=<query>` listing; the scraper
reads the `card video-item-*` result cards. Pornstar search uses the header
autocomplete endpoint `/search/suggests-all?q=…`, whose `stars` map carries
the pornstar name and profile URL. There is no separate pornstar search page
(`/pornstars?qry=…` ignores the query).

## Proxy

Proxy order: `--proxy`, `PEEKVIDS_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Cookies and rate limits

When a captcha has been solved in a browser, pass the resulting cookie header
through `PEEKVIDS_COOKIE` or `PEEKVIDS_COOKIES` (or seed the shared cookie
store). Cookies are sent with every scraper request.

PeekVids rate limits bursts of requests with a reCAPTCHA page ("Rate Limit
Exceeded"). The scraper detects that page, retries briefly with backoff, and
repeats an environment-proxied request directly once when the proxy egress is
the limited route. If the limit persists, URL/scene lookups report a clear
rate-limit error; search and name lookups return an empty result so Stash does
not log a scraper error for a rate-limited miss.

## Limitations

- PeekVids rate limits bursts of requests with a captcha ("Rate Limit
  Exceeded"). If both the proxy and direct routes stay limited, wait, or pass
  the captcha in a browser and supply the cookie via `PEEKVIDS_COOKIE` or
  `PEEKVIDS_COOKIES`.
- Pornstar profiles have no bio or aliases, and many have no image. Only the
  name, profile URL and (when present) the avatar are returned.
- The related channel is used as the studio. It is the network the uploader
  linked to, not a per-video production company in every case.
- PeekVids is an adult site (18+). Respect its terms of service.

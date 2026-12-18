# ukdevilz.com scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **ukdevilz.com**.

## Files

| File | Purpose |
| --- | --- |
| `ukdevilz.yml` | Stash script scraper. |
| `ukdevilz_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/ukdevilz.py` | yt-dlp plugin (`UkDevilzIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `ukdevilz.yml` and `ukdevilz_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://ukdevilz.com/watch/<owner>_<video>`, or search
   by title/filename.

Scene actions are `sceneByURL`, `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment`. Scene pages expose the title, OpenGraph thumbnail,
upload date, duration and a row of `/video/<tag>` links; those tags are
returned with the scene.

## Install the yt-dlp plugin

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://ukdevilz.com/watch/<owner>_<video>"
```

The plugin reads the signed MP4 qualities from the page's inline
`window.playlist` object, fetches the page for fresh URLs and sends the page as
the `Referer` to the media CDN.

## Standalone CLI

```bash
python3 ukdevilz_scraper.py scene \
  "https://ukdevilz.com/watch/<owner>_<video>"
python3 ukdevilz_scraper.py search "scene title"
python3 ukdevilz_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

The site's search form sends the query to `/video/<query>` (spaces as `+` or
`%20`); tag listings use the same route. The scraper reads the server-rendered
`item_link` cards for title, thumbnail and duration. A 404 is treated as an
empty result set.

## Proxy

Proxy order: `--proxy`, `UKDEVILZ_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Limitations

- Scene pages do not publish performers, a studio or a usable description, so
  those fields are omitted. Tags and the page's own title are returned.
- There are no performer, studio or group pages on the site, so the package
  provides scene actions only.
- ukdevilz is an adult site (18+). Respect its terms of service.

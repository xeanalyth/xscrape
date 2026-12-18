# apornvideo.com scraper

Stash scene and search-page metadata, a yt-dlp extractor and a standalone
Python CLI/script scraper for **apornvideo.com**.

## Files

| File | Purpose |
| --- | --- |
| `apornvideo.yml` | Stash script scraper. |
| `apornvideo_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/apornvideo.py` | yt-dlp plugin (`APornVideoIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `apornvideo.yml` and `apornvideo_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://www.apornvideo.com/video/<id>/<slug>/` (or
   `/embed/<id>/`), search by title/filename, or scrape a performer from a
   `/porn/<slug>/` search or category URL.

Scene actions are `sceneByURL`, `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment`. Scene pages expose the title, description, artwork
poster, upload date, duration, model and tag links. The site has no dedicated
performer pages: `/porn/<slug>/` is its search/category listing, so
`performerByURL` and `performerByFragment` turn that page into a performer
named from the page heading with the canonical page URL.

## Install the yt-dlp plugin

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://www.apornvideo.com/video/<id>/<slug>/"
```

The plugin reads the HLS master playlist and metadata from the page's Next.js
flight payload. It sends the scene page as the `Referer`, which the media CDN
requires.

## Standalone CLI

```bash
python3 apornvideo_scraper.py scene \
  "https://www.apornvideo.com/video/<id>/<slug>/"
python3 apornvideo_scraper.py search "scene title"
python3 apornvideo_scraper.py performer \
  "https://www.apornvideo.com/porn/<slug>/"
python3 apornvideo_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

The site's search box sends browser-side searches to `/porn/<slug>/`, where
the slug is the lowercased, hyphenated query. The scraper requests that listing
directly and reads the first page of video cards from the Next.js flight
payload (28 results at the time of writing). A query with no page returns HTTP
404, which is treated as an empty result set.

## Proxy

Proxy order: `--proxy`, `APORNVIDEO_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Limitations

- There are no dedicated performer, studio or group pages. The model name is
  only available on scene cards and scene pages; `/porn/<slug>/` is a search
  listing, not a profile, so performer scraping returns the heading and URL
  only.
- Search is a text/category listing rather than an exact-title index; partial
  or ambiguous titles may match an unrelated scene. The scraper scores results
  and returns an empty result when the best match is below the confidence
  floor.
- The site is an adult site (18+). Respect its terms of service.

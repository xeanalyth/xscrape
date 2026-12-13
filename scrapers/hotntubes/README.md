# hotntubes.com scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **hotntubes.com**.

## Files

| File | Purpose |
| --- | --- |
| `hotntubes.yml` | Stash script scraper. |
| `hotntubes_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/hotntubes.py` | yt-dlp plugin (`HotNtubesIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `hotntubes.yml` and `hotntubes_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://hotntubes.com/to/<id>-<slug>.html`, or search
   by title/filename.

Scene actions are `sceneByURL`, `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment`. Scene pages expose the title, OpenGraph artwork, a
direct MP4 and a `Tags:` row of `/top/<tag>` links; those tags are returned
with the scene.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/hotntubes
ln -sfn "$PWD/yt_dlp_plugins" \
  ~/.config/yt-dlp/plugins/hotntubes/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://hotntubes.com/to/<id>-<slug>.html"
```

The plugin reads the direct MP4 from the page's Playerjs setup and sends the
page as the `Referer`, which the media CDN requires.

## Standalone CLI

```bash
python3 hotntubes_scraper.py scene \
  "https://hotntubes.com/to/<id>-<slug>.html"
python3 hotntubes_scraper.py search "scene title"
python3 hotntubes_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

The site's own search form POSTs to `/search.php`, which redirects to
`/top/<query>` (spaces become underscores). The scraper requests that listing
directly and reads its `og-grid` result cards. A query with no matches returns
HTTP 404, which is treated as an empty result set.

## Proxy

Proxy order: `--proxy`, `HOTNTUBES_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Limitations

- Scene pages do not publish performers, a studio, a description, an upload
  date or a duration, so those fields are omitted. Tags are the only relational
  metadata available.
- There are no performer, studio or group pages on the site, so the package
  provides scene actions only.
- The page advertises an HLS manifest alongside the MP4. The HLS CDN answered
  HTTP 403 to direct requests during development, so the extractor uses the
  working direct MP4 only.
- Hotntubes is an adult site (18+). Respect its terms of service.

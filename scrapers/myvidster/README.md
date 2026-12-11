# myvidster.com scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **myvidster.com**.

MyVidster is a video bookmarking site rather than a video host. Each bookmark
page points at an external source/embed player. The Stash scraper reads the
bookmark metadata; the yt-dlp extractor follows the source chain and returns
the underlying media when it can.

## Files

| File | Purpose |
| --- | --- |
| `myvidster.yml` | Stash script scraper. |
| `myvidster_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/myvidster.py` | yt-dlp plugin (`MyVidsterIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `myvidster.yml` and `myvidster_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://www.myvidster.com/video/<id>/<slug>`,
   `/vsearch/<id>/<slug>`, or a mobile URL, or by filename when Stash passes
   a URL in the fragment. `sceneByName` is available but best-effort: the site
   returns loosely related bookmarks for most queries, so the scraper keeps
   only titles that match the query exactly, by prefix, or by high similarity.
   A distinctive performer name usually works; a generic scene title may
   return no results rather than a false positive.

MyVidster does not publish performer pages for the cast. `/profile/<name>`
pages are bookmarkers/curators, not performers, and the `/pornstars`,
`/models`, `/actors` and `/stars` pages are tag/collection pages for bookmarked
videos. Performer credits usually come from the external source, so this
package provides scene actions only and has no `performerByURL` action.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/myvidster
ln -sfn "$PWD/yt_dlp_plugins" \
  ~/.config/yt-dlp/plugins/myvidster/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://www.myvidster.com/video/<id>/..."
```

The extractor follows the bookmark's embed/original source and understands:

- direct `.mp4` / `.m3u8` URLs in the source page;
- jwplayer/videojs source objects;
- player endpoints such as `/api/stream` that return a `streaming_url`.

If the source host is unsupported and no media can be found, yt-dlp falls back
to processing the original source URL with its normal URL handling.

## Standalone CLI

```bash
python3 myvidster_scraper.py scene \
  "https://www.myvidster.com/video/<id>/..."
python3 myvidster_scraper.py search "MateoTomas"
python3 myvidster_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `MYVIDSTER_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- MyVidster is an aggregator, so a bookmark can point at any supported or
  unsupported external host.
- Bookmark metadata includes the bookmarker, source domain, views and tags;
  performer credits usually come from the external source, not MyVidster.
- MyVidster is an adult site (18+). Respect its terms of service.

## Performer catalogue

None. `/pornstars`, `/models`, `/actors` and `/stars` are tag/collection pages
for bookmarked videos, not performer profiles; the site is a bookmarking
service with user collections. Performer credits belong to the external source.

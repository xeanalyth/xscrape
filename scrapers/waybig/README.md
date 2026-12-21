# WAYBIG scraper

Stash metadata scraper and yt-dlp extractor for **waybig.com**, a gay porn
catalogue and review blog.

## Files

| File | Purpose |
| --- | --- |
| `waybig.yml` | Stash script scraper definition. |
| `waybig_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/waybig.py` | yt-dlp plugin for the direct MP4 player. |
| `tests/` | Offline parser, package and extractor tests. |

## Stash actions

- `sceneByURL` for `/video/<slug>-<id>.html`, `/blog/<YYYY>/<MM>/<DD>/<slug>/`
  and `/embed/<id>`.
- `sceneByName` searches the video catalogue and blog posts.
- `sceneByQueryFragment` reads the selected URL or looks the title up.
- `sceneByFragment` fetches the URL or cleans the filename, searches, then
  fetches the best match.
- `performerByURL` for `/pornstars/<slug>-<id>.html`.
- `performerByName` uses the closest-matches performer grid at
  `/pornstars/<query>/`.
- `performerByFragment` uses the selected URL or name lookup.

Tube video pages supply title, code, canonical URL, date, duration, artwork,
description, studio, performers, categories and tags. Blog posts supply title,
post ID, canonical URL, date, artwork, description, categories as tags,
performer tags and performer links; blog posts do not expose a studio field.
Performer profiles supply name, URL, image, biography, aliases, height,
hair/eye colour, ethnicity and optional tattoos/piercings.

## yt-dlp

`/video/`, `/blog/` and `/embed/` pages expose a direct MP4 source that the
bundled generic extractor can find, but the package ships a small `WayBigIE`
extractor so the title, description, thumbnail, date, duration and page ID are
set correctly for every scene shape, including MP4 sources nested in blog
posts and embed iframes.

```sh
yt-dlp 'https://www.waybig.com/video/<slug>-<id>.html'
yt-dlp 'https://www.waybig.com/blog/<YYYY>/<MM>/<DD>/<slug>/'
```

## Proxy

`WAYBIG_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case), with `NO_PROXY` honoured. `curl` handles HTTP(S) and SOCKS
proxies. Pass `--proxy` to override for one run.

## CLI

```bash
python3 waybig_scraper.py scene '<scene-url>'
python3 waybig_scraper.py performer '<performer-url>'
python3 waybig_scraper.py search 'Scene title'
python3 waybig_scraper.py performers 'Rocky Tate'
python3 waybig_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python -m pytest scrapers/waybig/tests -q
```

## Limitations

The bare `/embed/<id>` player page has no title or metadata of its own, so a
scene looked up directly from that URL falls back to a generated title and
poster only. Blog review posts do not expose a studio credit. Full scenes are
hosted by the featured studios; WAYBIG publishes trailers/teaser clips.

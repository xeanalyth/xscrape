# NicePorn scraper

Stash metadata scraper and yt-dlp extractor for **niceporn.tv**, an index of
videos hosted by other tube sites plus a smaller set of hosted `/xid/<id>/`
videos.

## Files

| File | Purpose |
| --- | --- |
| `niceporn.yml` | Stash script scraper definition. |
| `niceporn_scraper.py` | Scene parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/niceporn.py` | yt-dlp plugin that delegates to the source extractor. |
| `tests/` | Offline parser, package and extractor tests. |

## Stash actions

- `sceneByURL` for `/mov/<id>/<slug>/`, `/xid/<id>/`, `/embed/<id>/` and
  `/embedx/<id>/`.
- `sceneByName` uses `/cache/find/1/?format=ajax&s=<query>`.
- `sceneByQueryFragment` reads the selected URL or looks the title up.
- `sceneByFragment` fetches the URL or cleans the filename, searches, then
  fetches the best match.

Scene fields include title, code, canonical URL, date, duration, image,
source tube as the studio, and category/tag links. NicePorn has no performer
pages and its visible description is a generic SEO template, so neither
performers nor details are returned.

## Search

The `/find/?s=` page is JavaScript-rendered. The scraper requests the site's
own AJAX search endpoint directly, which returns server-rendered scene cards
and does not require a solver.

## yt-dlp

The `/mov/` pages embed the original source tube URL in `video_data` /
`play_u`; the plugin resolves affiliate wrappers through
`vp.privatez.link/data/<host>.json` and hands the source URL to the matching
yt-dlp extractor. For `/xid/` pages it delegates to the upstream XVideos URL.

```sh
yt-dlp 'https://niceporn.tv/mov/<id>/<slug>/'
```

## Proxy

`NICEPORN_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case), with `NO_PROXY` honoured. `curl` handles HTTP(S) and SOCKS
proxies. Pass `--proxy` to override for one run.

## CLI

```bash
python3 niceporn_scraper.py scene 'https://niceporn.tv/mov/<id>/<slug>/'
python3 niceporn_scraper.py search 'Scene title'
python3 niceporn_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python -m pytest scrapers/niceporn/tests -q
```

## Limitations

NicePorn has no performer or studio pages (`/tube/<slug>/` is a source-tube
listing, not a profile). `/mov/` scenes play on the source tubes, so downloads
depend on the matching yt-dlp extractor for that site.

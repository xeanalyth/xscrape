# BigVideo scraper

Stash metadata scraper and yt-dlp extractor for **bigvideo.net**, an index of
videos hosted by other tube sites.

## Files

| File | Purpose |
| --- | --- |
| `bigvideo.yml` | Stash script scraper definition. |
| `bigvideo_scraper.py` | Scene parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/bigvideo.py` | yt-dlp plugin that resolves the source video. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/video-<id>/<slug>/` and `/embed/<id>`.
- `sceneByName` — uses `/cache/find/1/?format=ajax&s=<query>`.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL` — `/star/<slug>/` profile pages (name, image, description).
- `performerByFragment` — selected star URL or name lookup.

Scene fields include title, date, duration, image, details, source tube,
performers (when linked) and categories.

## yt-dlp

BigVideo embeds the original tube link. The plugin reads it from
`video_data`/`play_u` and hands it to the matching extractor (Eporner,
xHamster, etc.). Affiliate wrappers such as `xh.partners` are resolved through
the player's public `vp.privatez.link/data/<host>.json` mapping.

```sh
yt-dlp 'https://bigvideo.net/video-jwvJs5efFwC/...'
```

## Proxy

`BIGVIDEO_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs
are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

# PrivateHomeClips scraper

Stash metadata scraper and yt-dlp extractor for **privatehomeclips.com**. The
site shares its backend (and video ids) with the HClips mirror.

## Files

| File | Purpose |
| --- | --- |
| `privatehomeclips.yml` | Stash script scraper definition. |
| `privatehomeclips_scraper.py` | API parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/privatehomeclips.py` | yt-dlp extractor using the KVS API. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/videos/<id>/<slug>/` and `/embed/<id>`.
- `sceneByName` — uses the site's JSON search endpoint.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL` — `/models/<slug>/` KVS model pages.
- `performerByName` / `performerByFragment` — model API lookup and search.

Scene fields include title, date, duration, image, details, channel studio,
performers and categories/tags. The HTML shell is client-rendered, so the
scraper talks to the public JSON API directly.

## yt-dlp

```sh
yt-dlp 'https://privatehomeclips.com/videos/3630599/malena-morgan-cam-show/'
```

The plugin reads `/api/videofile.php` and `/api/json/video/...` and decodes the
obfuscated base64 file URLs.

## Proxy

`PRIVATEHOMECLIPS_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`.
SOCKS URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

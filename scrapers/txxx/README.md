# Txxx scraper

Stash metadata scraper and yt-dlp extractor for **txxx.com** and its
**txxx.tube** mirror.

## Files

| File | Purpose |
| --- | --- |
| `txxx.yml` | Stash script scraper definition. |
| `txxx_scraper.py` | API parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/txxx.py` | yt-dlp extractor using the KVS API. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/videos/<id>/<slug>/`, `/video/<id>/` and `/embed/<id>` on
  `txxx.com` and `txxx.tube`.
- `sceneByName` — uses the site's JSON search endpoint.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL` — `/models/<slug>/` KVS model pages, including bio,
  birthdate, country, height, weight, measurements and aliases.
- `performerByName` / `performerByFragment` — model API lookup and search.

Scene fields include title, date, duration, image, details, performers,
categories/tags and a studio when the channel is a real one. The HTML shell is
client-rendered, so the scraper talks to the public JSON API directly.

## yt-dlp

```sh
yt-dlp 'https://txxx.com/videos/<id>/<slug>/'
```

The plugin reads `/api/videofile.php` and `/api/json/video/...` and decodes the
obfuscated base64 file URLs. It accepts `txxx.com`, `txxx.tube` and `txxx.me`,
and also the hdzog.com/hdzog.tube and upornia.com/upornia.tube hosts covered by
yt-dlp's bundled extractor, so installing the xscrape plugin tree does not
shadow HDZog or Upornia downloads.

## Proxy

`TXXX_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs are
normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

# ZenPorn scraper

Stash metadata scraper and yt-dlp extractor for **zenporn.com**, a KVS partner
aggregator.

## Files

| File | Purpose |
| --- | --- |
| `zenporn.yml` | Stash script scraper definition. |
| `zenporn_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/zenporn.py` | yt-dlp extractor for the embedded partner player. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>` pages.
- `sceneByName` — searches `/search/?s=<query>`.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL`, `performerByName`, `performerByFragment` — `/pornstar/<slug>/` pages.

Scene fields include title, date, duration, image, details, source studio,
performers and tags. Performers come from the page's `/pornstar/` links, then
from JSON-LD `actors` (including the JSON-encoded string form), and finally
from a conservative `with <Name>` / `starring <Name>` clause in the title.
A bare `"actors":"[]"` is treated as no performers rather than two bracket
characters.

## yt-dlp

The plugin follows the page's partner embed URL and reads the player's
`/api/videofile.php` and `/api/json/video/...` endpoints, decoding the
homoglyph-obfuscated base64 file URLs.

```sh
yt-dlp 'https://zenporn.com/video/<id>/...'
```

## Proxy

`ZENPORN_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs
are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

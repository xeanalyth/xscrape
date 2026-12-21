# Nuvid scraper

Stash metadata scraper and yt-dlp extractor for **nuvid.com**, including the
mobile `m.nuvid.com` URLs.

## Files

| File | Purpose |
| --- | --- |
| `nuvid.yml` | Stash script scraper definition. |
| `nuvid_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/nuvid.py` | yt-dlp extractor using the player config JSON. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>` on desktop and mobile hosts.
- `sceneByName` — uses `/search/videos/<query>`.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL`, `performerByName`, `performerByFragment` — `/pornstar/<id>/<slug>`.

Scene fields include title, date, duration, image, uploader-as-studio,
performers and categories. The date is derived from the page's “Added by …
N days” age, so it can be off by a day.

## yt-dlp

The plugin reads `/player_config_json/` and exposes every available MP4
quality (`360p`, `720p`, `4k` when present). It is a local replacement for the
official `NuvidIE` shipped with yt-dlp 2026.12.06; re-check upstream when live
extraction regresses.

```sh
yt-dlp 'https://www.nuvid.com/video/<id>/<slug>'
```

## Proxy

`NUVID_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs are
normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

# FamilyStrokes scraper

Stash metadata scraper and yt-dlp extractor for **familystrokes.com**, a
TeamSkeet/Gamma tour site.

## Files

| File | Purpose |
| --- | --- |
| `familystrokes.yml` | Stash script scraper definition. |
| `familystrokes_scraper.py` | Scene/performer parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/familystrokes.py` | yt-dlp extractor for the public trailer. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/movies/<slug>`.
- `sceneByName` — `/search?filter=<query>`.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL`, `performerByName`, `performerByFragment` — `/models/<slug>`
  profile pages.

Scene fields include title, date, image, details, studio, performers and tags.
The full scene duration is not exposed on the public tour page, so it is
omitted rather than guessed.

## yt-dlp

The full scene is members-only. The plugin resolves the embedded Cloudflare
Stream id through TeamSkeet's public stream endpoint and returns the HLS
qualities for the free trailer, each labelled `Free public trailer`.

```sh
yt-dlp 'https://www.familystrokes.com/movies/testing-limits-i-know-you-want-me-bro-just-take-me'
```

## Proxy

`FAMILYSTROKES_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS
URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

# 21Sextury scraper

Stash metadata scraper and yt-dlp extractor for **21sextury.com**, a
Gamma/Adult Time freetour.

The freetour is a single-page app. Its public Algolia index carries the full
scene metadata (title, description, date, duration, categories, actors, images
and trailer URLs), so this package does not parse the SPA markup. Scene
searches are filtered to the 21 Sextury network, and performer searches to
profiles in the 21 Sextury network.

## Files

| File | Purpose |
| --- | --- |
| `21sextury.yml` | Stash script scraper definition. |
| `21sextury_scraper.py` | Scene/performer API parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/21sextury.py` | yt-dlp extractor for the free public trailers. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/en/video/<site>/<slug>/<clip-id>` and `/en/video/<clip-id>`.
- `sceneByName` — Algolia `all_scenes` search across the 21 Sextury network.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL`, `performerByName`, `performerByFragment` — Algolia
  `all_actors_latest_desc` profiles.

Scene fields include title, date, duration, image, details, studio, performers
(with profile URLs) and categories/tags. Performer fields include name, image,
profile URL, gender, aliases and physical attributes when the index has them.

## yt-dlp

The full scenes are members-only. The plugin returns the free public trailer
qualities and labels each format `Free public trailer`.

```sh
yt-dlp 'https://www.21sextury.com/en/video/<site>/<slug>/<id>'
```

## Proxy

`SEXTURY21_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case). SOCKS URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

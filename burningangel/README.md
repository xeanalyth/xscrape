# Burning Angel scraper

Stash metadata scraper and yt-dlp extractor for **burningangel.com**, a
Gamma/Adult Time freetour.

The freetour is a single-page app. Its public Algolia index carries the full
scene metadata (title, description, date, duration, categories, actors, images
and trailer URLs), so this package does not parse the SPA markup.

## Files

| File | Purpose |
| --- | --- |
| `burningangel.yml` | Stash script scraper definition. |
| `burningangel_scraper.py` | Scene/performer API parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/burningangel.py` | yt-dlp extractor for the free public trailers. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/en/video/<sitename>/<slug>/<clip-id>`.
- `sceneByName` — Algolia `all_scenes` search.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL`, `performerByName`, `performerByFragment` — Algolia
  `all_actors_latest_desc` profiles.

Scene fields include title, date, duration, image, details, studio, performers
(with profile URLs) and categories/tags. Performer fields include name, image,
profile URL, gender, aliases and physical attributes when the index has them.

## yt-dlp

The full scenes are members-only. The plugin returns the free public trailer
qualities (160p through 4k) and labels each format `Free public trailer`.

```sh
yt-dlp 'https://www.burningangel.com/en/video/burningangel/Shadowbanned-Part-3/197448'
```

## Proxy

`BURNINGANGEL_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS
URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

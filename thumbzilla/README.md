# Thumbzilla scraper

Metadata scraper for **thumbzilla.com**, the Pornhub-network tube.

Current scene URLs use `/watch/<numeric-id>/`; the scraper also accepts
`/embed/<id>/` and older `/video/<viewkey>/` links.

## Files

| File | Purpose |
| --- | --- |
| `thumbzilla.yml` | Stash script-scraper definition. |
| `thumbzilla_scraper.py` | Stash script scraper, CLI and batch tool. |
| `yt_dlp_plugins/extractor/thumbzilla.py` | yt-dlp plugin (`ThumbzillaIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser tests and recorded fixtures. |

## Stash actions

- `sceneByURL` — watch, embed and legacy video URLs.
- `sceneByName` — Thumbzilla search results.
- `sceneByQueryFragment` — selected search result or title lookup.
- `sceneByFragment` — cleaned filename search, then full scene fetch.
- `performerByURL` — `/pornstar/<slug>/` profiles (bio, birthdate, height,
  weight, measurements, aliases and country).
- `performerByName` — performer links from the site search page.
- `performerByFragment` — selected performer URL or name lookup.

Scene metadata comes from the page's schema.org JSON-LD and video tag chips:
title, date, duration, thumbnail, studio, performers and tags.

## yt-dlp

The plugin reads the signed 720p JSON-LD URL plus the page's HLS/MP4
`mediaDefinitions` block.

```sh
yt-dlp 'https://www.thumbzilla.com/watch/314883491/'
```

## Proxy

`THUMBZILLA_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`; SOCKS
URLs are normalised to `socks5h://`/`socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

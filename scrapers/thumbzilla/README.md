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
title, date, duration, thumbnail, studio, performers and tags. Search results
return each scene card's thumbnail URL so Scrape Orchestrator can display
candidate artwork.

## yt-dlp

The plugin reads the page's HLS/MP4 `mediaDefinitions` block and resolves
the `/media/hls/` and `/media/mp4/` JSON endpoints into the signed quality
formats. The JSON-LD `ImageObject`/`VideoObject` image URL is used only as
the poster, not as a video format. It tracks the official yt-dlp 2026.12.06
`PornHubIE`/Thumbzilla handling while fixing the media endpoint resolution;
re-check upstream when live extraction regresses.

```sh
yt-dlp 'https://www.thumbzilla.com/watch/<id>/'
```

## Proxy

`THUMBZILLA_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`; SOCKS
URLs are normalised to `socks5h://`/`socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

# AnyPorn scraper

Stash metadata scraper and yt-dlp extractor for **anyporn.com**. The Python
scraper has no third-party dependencies.

## Files

| File | Purpose |
| --- | --- |
| `anyporn.yml` | Stash script scraper definition. |
| `anyporn_scraper.py` | Parser, CLI, batch tool and Stash script protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/anyporn.py` | New yt-dlp extractor (no bundled IE). |
| `tests/` | Offline unit tests and trimmed fixtures. |

Install `anyporn.yml` and `anyporn_scraper.py` together in the Stash scrapers
directory, or make the `script:` path absolute in the YAML.

## Stash actions

- `sceneByURL` — `/<id>/` and `/embed/<id>/` pages.
- `sceneByQueryFragment` — re-reads the URL selected in the query dialog.
- `sceneByName` — searches `/search/<query>/` and returns scene cards.
- `sceneByFragment` — cleans the filename, searches by title, then fetches the
  best match's full page for performers/tags/studio.
- `performerByURL` — `/models/<slug>/` pages.
- `performerByName` — tries `/models/<slug>/` directly, then falls back to the
  cast of matching scenes.
- `performerByFragment` — uses the fragment URL when present, otherwise the
  name lookup.

## Scene fields

Title, description, date, image, duration, studio, performers and
categories/tags. Scene metadata comes from the page's schema.org
`VideoObject` JSON-LD block (`name`, `description`, `thumbnailUrl`,
`uploadDate`, `duration`) and the server-rendered Video Info block, which
supplies the channel (`/channel/<slug>/`), category links
(`/categories/<slug>/`), model links (`/models/<slug>/`) and the description
fallback. The site's `content_source` JS value is used as a name-only studio
when a scene has no channel link.

Performer pages only expose the model name and their video list, so performer
fragments contain the name and URL.

## Proxy support

`--proxy` or `ANYPORN_PROXY` overrides the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables. `socks5://` and `socks4://`
are normalised to `socks5h://` / `socks4a://` so DNS is resolved by the proxy.
`curl` is used whenever a proxy is configured; `curl_cffi` is an optional
TLS-impersonation fallback for browser challenges.

## CLI

```bash
python3 anyporn_scraper.py scene 'https://anyporn.com/<id>/'
python3 anyporn_scraper.py search 'scene title'
python3 anyporn_scraper.py performer 'https://anyporn.com/models/<slug>/'
python3 anyporn_scraper.py performers 'Model Name'
python3 anyporn_scraper.py batch urls.txt --out scenes.jsonl
```

The yt-dlp plugin exposes the 360p and 720p MP4 sources published in the watch
page's player `sources` object (with the JSON-LD `contentUrl` as a fallback).
Exercise it after installing the repository plugin tree:

```bash
./install.sh --no-stash
yt-dlp -F 'https://anyporn.com/<id>/'
```

## Tests

```bash
python3 -m pytest scrapers/anyporn/tests -q
```

The tests use trimmed HTML fixtures and never touch the network.

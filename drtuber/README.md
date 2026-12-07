# DrTuber scraper

Stash metadata scraper and yt-dlp extractor for **drtuber.com**. The Python
scraper has no third-party dependencies.

## Files

| File | Purpose |
| --- | --- |
| `drtuber.yml` | Stash script scraper definition. |
| `drtuber_scraper.py` | Parser, CLI, batch tool and Stash script protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/drtuber.py` | yt-dlp override for the bundled DrTuber extractor. |
| `tests/` | Offline unit tests and trimmed fixtures. |

Install `drtuber.yml` and `drtuber_scraper.py` together in the Stash scrapers
directory, or make the `script:` path absolute in the YAML.

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>` and `/embed/<id>` on DrTuber and its
  `.club` / `.desi` / `.mobi` mirrors.
- `sceneByQueryFragment` — re-reads the URL selected in the query dialog.
- `sceneByName` — searches `/search/videos/<query>` and returns scene cards.
- `sceneByFragment` — cleans the filename, searches by title, then fetches the
  best match's full page for performers/tags/studio.
- `performerByURL` — `/pornstar/<slug>` pages.
- `performerByName` — tries `/pornstar/<slug>` directly, then falls back to the
  cast of matching scenes.
- `performerByFragment` — uses the fragment URL when present, otherwise the
  name lookup.

## Scene fields

Title, image, URL, duration, studio (channel or uploader), performers and
categories/tags. DrTuber does not publish a scene-level release date on the
watch page, so `date` is omitted.

## Why a script?

DrTuber's player endpoint only returns JSON when the request sends the player's
`Accept` header:

```text
Accept: application/json, text/javascript, */*; q=0.01
```

Without it the endpoint returns `[]`. The script sends that header on every
player request. The same omission breaks the bundled yt-dlp extractor, so the
local plugin overrides it and also exposes all available `lq`, `hq` and `4k`
MP4 files plus the channel and pornstar metadata.

## Proxy support

`--proxy` or `DRTUBER_PROXY` overrides the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables. `socks5://` and `socks4://`
are normalised to `socks5h://` / `socks4a://` so DNS is resolved by the proxy.
`curl` is used whenever a proxy is configured; `curl_cffi` is an optional
TLS-impersonation fallback for browser challenges.

## CLI

```bash
python3 drtuber_scraper.py scene 'https://www.drtuber.com/video/9307190/example'
python3 drtuber_scraper.py search 'abella danger'
python3 drtuber_scraper.py performer 'https://www.drtuber.com/pornstar/abella-danger'
python3 drtuber_scraper.py performers 'Abella Danger'
python3 drtuber_scraper.py batch urls.txt --out scenes.jsonl
```

The yt-dlp plugin can be exercised from the repository root with:

```bash
~/getdown/.venv/bin/yt-dlp --plugin-dirs /home/jared/xscrape -F '<scene url>'
```

## Tests

```bash
~/getdown/.venv/bin/python -m pytest tests -q
```

The tests use trimmed HTML/JSON fixtures and never touch the network.

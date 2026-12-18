# IcePorn scraper

Stash metadata scraper and yt-dlp extractor for **iceporn.com**. The Python
scraper has no third-party dependencies.

## Files

| File | Purpose |
| --- | --- |
| `iceporn.yml` | Stash script scraper definition. |
| `iceporn_scraper.py` | Parser, CLI, batch tool and Stash script protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/iceporn.py` | New yt-dlp extractor (no bundled IE). |
| `tests/` | Offline unit tests and trimmed fixtures. |

Install `iceporn.yml` and `iceporn_scraper.py` together in the Stash scrapers
directory, or make the `script:` path absolute in the YAML.

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>` and `/embed/<id>` on IcePorn and its
  `.club` / `.net` mirrors.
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

Title, date, image, URL, duration, studio, performers and categories/tags.
The studio comes from the scene's external `Website:` link when present, then
the channel, and otherwise defaults to IcePorn itself; the submitter (`/user/`)
is never used as the studio. IcePorn shows the publish date as a relative value
such as `7 days ago`; the scraper converts it to an ISO date using the current
UTC day and the same relative value is exposed by the yt-dlp extractor as
`upload_date`.

## Why a script?

IcePorn shares DrTuber's player backend. Its player endpoint only returns JSON
when the request sends the player's `Accept` header:

```text
Accept: application/json, text/javascript, */*; q=0.01
```

Without it the endpoint returns `[]`. The script sends that header on every
player request. The yt-dlp plugin reads the same endpoint and exposes all
available `lq`, `hq` and `4k` MP4 files.

## Proxy support

`--proxy` or `ICEPORN_PROXY` overrides the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables. `socks5://` and `socks4://`
are normalised to `socks5h://` / `socks4a://` so DNS is resolved by the proxy.
`curl` is used whenever a proxy is configured; `curl_cffi` is an optional
TLS-impersonation fallback for browser challenges.

## CLI

```bash
python3 iceporn_scraper.py scene 'https://www.iceporn.com/video/<id>/example'
python3 iceporn_scraper.py search 'abella danger'
python3 iceporn_scraper.py performer 'https://www.iceporn.com/pornstar/<name>'
python3 iceporn_scraper.py performers 'Abella Danger'
python3 iceporn_scraper.py batch urls.txt --out scenes.jsonl
```

The yt-dlp plugin can be exercised after installing it with the repository
installer:

```bash
./install.sh --no-stash
yt-dlp -F '<scene url>'
```

## Tests

```bash
python3 -m pytest tests -q
```

The tests use trimmed HTML/JSON fixtures and never touch the network.

# HDZog scraper

Metadata scrapers for [Stash](https://stashapp.cc) for **hdzog.com** and its
**hdzog.tube** mirror, plus a standalone Python CLI and batch tool.

hdzog runs a JavaScript single-page app: the HTML shell is empty and every page
is populated from a public JSON API. These scrapers read that API directly, so
no browser, Chrome driver or CDP is required.

## Files

| File | Purpose |
| --- | --- |
| `hdzog.yml` | Stash script scraper. |
| `hdzog_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/` | Offline unit tests and API fixtures. |

## Package manifest

`manifest` is Stash's installed-package manifest format. It describes the
installable script scraper plus its Python helper
(`files: [hdzog.yml, hdzog_scraper.py]`). After editing packaged files, refresh
the manifest values from the repository root:

```bash
python3 builder/bump_manifest_versions.py
```

## Install the scraper

1. Copy `hdzog.yml` and `hdzog_scraper.py` into your Stash scrapers directory.
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene or performer from a hdzog.com URL, or use the query dialog.

## Stash actions

- `sceneByURL` — `/videos/<id>/<slug>/` and `/embed/<id>/` on `hdzog.com`
  and `hdzog.tube`.
- `sceneByName` — searches the site's JSON API and returns matching scenes.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then returns the best match.
- `performerByURL` — `/models/<slug>/` model pages, including image, birthdate,
  country, height, weight, measurements and aliases.
- `performerByName` / `performerByFragment` — model suggestion API and lookup.

Scene fields include title, date, duration, image, details, studio (the channel,
or the content source), performers, categories and tags.

## Standalone Python CLI

No third-party Python packages are needed. `curl` is only required when a proxy
is configured.

```bash
python3 hdzog_scraper.py scene 'https://hdzog.com/videos/<id>/<slug>/'
python3 hdzog_scraper.py search "Freeway Loads Feat Autumn Briggs"
python3 hdzog_scraper.py model 'https://hdzog.com/models/<slug>/'
python3 hdzog_scraper.py models autumn
python3 hdzog_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `scene` and `model` print fragments in the shape
Stash accepts for script scrapers.

## Proxy / geoblocking

The scraper honours the same proxy environment Stash runs with, in this order:

1. `--proxy` command-line option
2. `HDZOG_PROXY`
3. `HTTPS_PROXY` / `https_proxy`
4. `HTTP_PROXY` / `http_proxy`
5. `ALL_PROXY` / `all_proxy`

`NO_PROXY`/`no_proxy` is honoured for environment-derived proxies; an explicit
`--proxy` always wins. `curl` is used for proxied requests and supports HTTP(S)
and SOCKS proxies. The proxy is never hard-coded in the files.

## Downloading with yt-dlp

yt-dlp's bundled `TxxxIE` extractor covers `hdzog.com` and `hdzog.tube`, so no
site-specific plugin is shipped. The local Txxx plugin in this repository also
accepts the hdzog hosts, keeping downloads working when the xscrape plugin tree
is installed.

```bash
yt-dlp 'https://hdzog.com/videos/<id>/<slug>/'
```

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded API responses in `tests/fixtures/` and never touch the
network.

## Limitations

- The JSON endpoints are unofficial and can change without notice.
- Only public scene/performer metadata is scraped; media is not downloaded by
  the Stash scraper.
- Some content may be geo-restricted. Use the proxy support if needed.
- hdzog.com is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

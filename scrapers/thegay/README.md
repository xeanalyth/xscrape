# TheGay scraper

Metadata scrapers for [Stash](https://stashapp.cc) and a yt-dlp extractor for
**thegay.com** and its **thegay.tube** and **thegay.cc** mirrors, plus a
standalone Python CLI and batch tool.

TheGay is a JavaScript single-page app: the HTML shell is empty and every page
is populated from a public JSON API. These scrapers read that API directly, so
no browser, Chrome driver or CDP is required.

## Files

| File | Purpose |
| --- | --- |
| `thegay.yml` | Stash script scraper. |
| `thegay_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `yt_dlp_plugins/extractor/thegay.py` | yt-dlp plugin (`TheGayIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and recorded API fixtures. |

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

- `sceneByURL` — `/videos/<id>/<slug>/` and `/embed/<id>/` on `thegay.com`,
  `thegay.tube` and `thegay.cc`.
- `sceneByName` — uses the site's JSON search endpoint.
- `sceneByFragment` / `sceneByQueryFragment` — reads the scene URL when it is
  one of the site's hosts, otherwise cleans the filename/title, searches, and
  fetches the best match.
- `performerByURL` — `/models/<slug>/` model profiles, including biography,
  birthdate, country, gender, height, weight, measurements and aliases.
- `performerByName` / `performerByFragment` — model lookup by slug or through
  the scene search and linked models.

Scene fields include title, code, date, duration, artwork, description,
performers, categories/tags and a studio when the channel is a real one. The
site's placeholder "FULL VIDEO" channel is ignored as a studio.

## yt-dlp

The plugin reads `/api/videofile.php` and `/api/json/video/...` and decodes the
obfuscated base64 file URLs.

```bash
./install.sh --no-stash
yt-dlp 'https://thegay.com/videos/<id>/<slug>/'
```

## CLI

```bash
python3 thegay_scraper.py scene 'https://thegay.com/videos/<id>/<slug>/'
python3 thegay_scraper.py search "scene title"
python3 thegay_scraper.py model 'https://thegay.com/models/<slug>/'
python3 thegay_scraper.py models "Performer Name"
python3 thegay_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `THEGAY_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies, and SOCKS URLs
are normalised for `curl`.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded API responses and tests never touch the network.

## Limitations

- The JSON endpoints are unofficial and can change without notice.
- Some videos' API payloads do not link models even when the title names the
  performers, so `performers` can be empty for those scenes.
- Thegay is an adult tube (18+). Respect its terms of service.

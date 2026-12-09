# AdultFilmIndex scraper

Stash group and performer metadata for **adultfilmindex.com**, plus a standalone
Python CLI.

AdultFilmIndex is a metadata database, not a video host. Movie pages map to
Stash **groups**.

## Files

| File | Purpose |
| --- | --- |
| `adultfilmindex.yml` | Stash script scraper. |
| `adultfilmindex_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `adultfilmindex.yml` and `adultfilmindex_scraper.py` into your Stash
scrapers directory, then reload scrapers in **Settings → Metadata Providers**.

- Movie/group URLs: `/movie/<id>/<slug>`
- Performer URLs: `/actor/<id>/<slug>`

The movie scraper uses the public Stash API endpoint
`/api/v1/stash/movie/<id>` with the beta bearer key used for this
endpoint. Performer pages are parsed from HTML.

The performer image CDN blocks Stash's default image-fetch User-Agent with
HTTP 418, so the scraper fetches the image itself with the allowed
`stashjson` agent and returns a base64 `data:` URI. If that fetch fails it
falls back to the original image URL.

## CLI

```bash
python3 adultfilmindex_scraper.py group \
  "https://www.adultfilmindex.com/movie/698585/swingers-party-14-swinging-bi-couples"

python3 adultfilmindex_scraper.py performer \
  "https://www.adultfilmindex.com/actor/14776/mike"

python3 adultfilmindex_scraper.py batch movies.txt --out groups.jsonl
```

## Proxy

Proxy order: `--proxy`, `ADULTFILMINDEX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded API/HTML responses and tests never touch the network.

## Limitations

- The API bearer token is a public beta key and may change.
- AdultFilmIndex is a metadata database: it does not provide full videos.
- Performer search by name is not implemented; use the performer URL.

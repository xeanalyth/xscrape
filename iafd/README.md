# IAFD scraper

Stash group, scene and performer metadata for **iafd.com** (Internet Adult Film
Database), plus a standalone Python CLI.

IAFD is a metadata database, not a video host. Title pages map naturally to
Stash **groups** and can also populate scene metadata.

## Files

| File | Purpose |
| --- | --- |
| `iafd.yml` | Stash script scraper. |
| `iafd_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `iafd.yml` and `iafd_scraper.py` into your Stash scrapers directory, then
reload scrapers in **Settings → Metadata Providers**.

- Titles/groups/scenes: `/title.rme/id=...` or `/title.rme/title=...`
- Performers: `/person.rme/id=...` or `/person.rme/perfid=...`
- Search: `results.asp?searchtype=comprehensive&searchstring=...` feeds
  `sceneByName` and `performerByName`. `sceneByFragment` and
  `performerByFragment` search by filename/name, then fetch the best match.

## CLI

```bash
python3 iafd_scraper.py title \
  "https://www.iafd.com/title.rme/id=1eda0508-407c-4eaf-bf5b-ca4b5e4941e9"

python3 iafd_scraper.py scene \
  "https://www.iafd.com/title.rme/id=1eda0508-407c-4eaf-bf5b-ca4b5e4941e9"

python3 iafd_scraper.py performer \
  "https://www.iafd.com/person.rme/id=28674aa8-bcb3-43da-a979-d30f6aa7ef13"

python3 iafd_scraper.py batch titles.txt --out groups.jsonl
```

## Proxy

Proxy order: `--proxy`, `IAFD_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- IAFD is a metadata database: it does not provide full videos.
- Some titles and performers have very sparse data (`No data`).
- IAFD's WAF may challenge non-browser clients; the script sends a browser UA.

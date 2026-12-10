# Aznude scraper

Stash metadata scraper for **aznude.com** scenes. Aznude has celebrity and movie
pages but no performer pages, so this scraper is scene-only.

## Files

| File | Purpose |
| --- | --- |
| `aznude.yml` | Stash scraper definition (script actions). |
| `aznude_scraper.py` | Parser, CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and trimmed fixtures. |

Install `aznude.yml` and `aznude_scraper.py` together in the Stash scrapers
directory (or make the `script:` path absolute in the YAML).

## Actions

- `sceneByURL` — `aznude.com/azncdn/<hash>/<hash>-hd.html` and
  `aznude.com/embed/<hash>-hd.html`.
- `sceneByQueryFragment` — re-reads the URL selected in the query dialog.
- `sceneByName` — uses Aznude's token-gated JSON search endpoint and returns
  scene cards.
- `sceneByFragment` — cleans the filename, searches by title, then fetches the
  best match's full page for cast, tags and relative date.

## Fields

Title, details, date, image, URL, duration, performers (celebrity cast) and
tags. Aznude does not expose a studio/production-company field, so studio is
omitted.

Dates are relative ("5 days ago") on scene pages. The parser converts them
against the current UTC date; the JSON search results sometimes carry an
absolute `date_added`, which is used for `sceneByName`/`sceneByFragment`
results.

## CLI

```bash
python3 aznude_scraper.py scene https://www.aznude.com/azncdn/2fb55500d4ad413cad49f98ad2e7e244/2fb55500d4ad413cad49f98ad2e7e244-hd.html
python3 aznude_scraper.py search "Sara Boustany"
python3 aznude_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest tests -q
```

The tests use trimmed HTML/JSON fixtures and never touch the network.

## Performers

Aznude's celebrity catalogue is a real performer source. `performerByURL`
handles `/view/celeb/<letter>/<slug>.html` pages, and `performerByName` /
`performerByFragment` search the public celebrity JSON endpoint. Profiles
provide name, biopic image, birthday, country code, ethnicity, hair colour and
aliases. The catalogue is browsable at `/browse/celebs/`.

## Limitations

- Celebrity pages do not publish a biography, so `details` is not set.
- No studio field: the site only names the source movie/TV title, which is not
  a production studio.
- Search depends on Aznude's public search-token endpoint. If the site changes
  that endpoint, update `SEARCH_BASES` / `search_json` in the script.

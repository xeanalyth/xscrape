# FAKings scraper

Stash metadata scraper for **fakings.com** scenes and performers.

FAKings is a paid/preview site. Watch pages expose metadata, a poster and the
cast, but not an unauthenticated video file. This package only reads metadata;
it does not attempt to bypass the paywall or scrape protected media.

## Files

| File | Purpose |
| --- | --- |
| `fakings.yml` | Stash script scraper configuration. |
| `fakings_scraper.py` | API/RSC parser, CLI and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline tests with trimmed live-page fixtures. |

Install `fakings.yml` and `fakings_scraper.py` in the same Stash scrapers
directory, or make the script path absolute in the YAML.

## URL forms

- Scene: `https://fakings.com/video/<slug>`
- Scene with locale: `https://fakings.com/en/video/<slug>` or
  `https://fakings.com/es/video/<slug>`
- Performer: `https://fakings.com/en/actrices-porno/<slug>` (women) or
  `https://fakings.com/en/actores-porno/<slug>` (men)

## Stash actions

`fakings.yml` provides:

- `sceneByURL`
- `sceneByQueryFragment`
- `sceneByName`
- `sceneByFragment`
- `performerByURL`
- `performerByName`
- `performerByFragment`

Scene metadata comes from the public FAKNetworks API
(`/v1/public/videos/<slug>?lang=en`), with the Next.js RSC flight payload and
schema.org `VideoObject` JSON-LD as fallbacks. Search uses `/v1/search`.
`sceneByFragment` cleans the filename (extension, resolution and FAKings site
noise) before searching.

## Fields

Scene: title, details, image, URL, date, duration, studio (`FAKings`),
performers (with `actrices-porno`/`actores-porno` profile URLs) and tags
(categories plus the series title).

Performer: name, image, URL, gender and biography/description. Performer names
are normalised before being returned to Stash: `-`/`_` become spaces,
CamelCase is split (`HarleyBrown` → `Harley Brown`), duplicates are removed
case-insensitively, and single-word fragments are dropped when the full
multi-word name is also present (`Harley` and `Brown` alongside `Harley Brown`).

## Proxy handling

`FAKINGS_PROXY` is checked first, then `HTTPS_PROXY`, `HTTP_PROXY` and
`ALL_PROXY` (upper or lower case). `socks5://` is rewritten to `socks5h://` and
`socks4://` to `socks4a://`, so DNS is resolved by the proxy in containers. A
`curl` subprocess keeps SOCKS proxies working, and urllib handles the direct
case.

## CLI

```bash
python3 fakings_scraper.py scene 'https://fakings.com/en/video/<slug>'
python3 fakings_scraper.py search 'bukkake'
python3 fakings_scraper.py performer 'https://fakings.com/en/actrices-porno/<name>'
python3 fakings_scraper.py performers 'Ainara'
python3 fakings_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest fakings/tests -q
```

The tests never touch the network. They exercise the RSC/JSON-LD parsers,
API-object conversion, search result conversion, URL normalisation and the
Stash action dispatcher.

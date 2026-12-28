# Freeones scraper

Stash metadata scraper for **freeones.com** (and the legacy `freeones.xxx`
host). Freeones is a metadata catalogue: movie pages combine a scene/group
record with cover art, cast, studio, release date and tags; performer profiles
carry structured personal/appearance fields and a biography. Full media is paid
or external, so this package is metadata-only with no yt-dlp extractor.

This package is an adoption of the community `FreeonesCommunity` scraper,
rewritten as a script scraper using the current page markup (the old
`data-fxgp-bio-field-container` XPaths are gone).

## Files

| File | Purpose |
| --- | --- |
| `freeones.yml` | Stash script scraper definition. |
| `freeones_scraper.py` | Parser, URL helpers, search and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, search and Stash wiring tests. |

## Stash actions

- `sceneByURL` — `/movie/<slug>/` or legacy `/vod/<slug>/`.
- `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`.
- `groupByURL` — the same movie page mapped to a Stash group with duration,
  studio, director, date and front/back images.
- `performerByURL` — `/<slug>/` or `/<slug>/bio/`.
- `performerByName`, `performerByFragment`.

Scene lookups return title, canonical URL, date, duration, artwork, studio,
cast and normalised tags. Performer lookups return the name, canonical and
social URLs, birthdate, death date, gender, country, ethnicity, hair/eye colour,
height, weight, measurements, career dates, tattoos, piercings and biography.
Final scene, group and performer results embed artwork as a data URI.

`--index` lists current movie cards from the Freeones movies index using the
same `safari17_0` request path.

## Proxy

`FREEONES_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case). Requests use `curl_cffi` with the `safari17_0` browser fingerprint
by default because other fingerprints are challenged by Cloudflare. Override
with `FREEONES_IMPERSONATE` if needed.

## Tests

```sh
python3 -m pytest scrapers/freeones/tests -q
```

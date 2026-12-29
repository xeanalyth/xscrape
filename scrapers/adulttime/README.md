# Adult Time network scraper

Stash metadata scraper for the **Adult Time** network
(`adulttime.com`, `puretaboo.com`, `girlsway.com`, `devilsfilm.com`,
`joymii.com`, `21naturals.com` and the rest of the family). The network's
freetour sites share the same Gamma/Algolia catalogue; this package uses that
public search API and needs no browser.

`21sextury.com` and `femalesubmission.com` keep their own dedicated
`21sextury` and `femalesubmission` packages, so their URLs are handled there
rather than duplicated here.

## Files

| File | Purpose |
| --- | --- |
| `adulttime.yml` | Stash script scraper definition. |
| `adulttime_scraper.py` | Algolia client, parsers, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/en/video/<sitename>/<slug>/<id>` on any supported network
  site.
- `sceneByName`, `sceneByQueryFragment`, `sceneByFragment`.
- `galleryByURL` — `/en/photo/<slug>/<set-id>` or a video URL whose scene has
  an attached photoset.
- `galleryByFragment`.
- `groupByURL` — `/en/dvd/<slug>/<movie-id>` or `/en/movie/<slug>/<id>`.
- `performerByURL` — `/en/pornstar/view/<name>/<actor-id>`.
- `performerByName`, `performerByFragment`.

Scene results include title, code, release date, duration, image, details,
studio (with the network parent where StashDB models one), performers with
profile URLs, and categories/content tags. Galleries and groups map the
photoset/movie records to Stash galleries and groups.

## Proxy

`ADULTTIME_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case). SOCKS URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

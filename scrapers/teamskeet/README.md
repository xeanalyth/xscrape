# TeamSkeet scraper

Stash metadata scraper, yt-dlp extractor and standalone CLI for
**teamskeet.com**, the TeamSkeet/Reptyle network tour site.

## Files

| File | Purpose |
| --- | --- |
| `teamskeet.yml` | Stash script scraper definition. |
| `teamskeet_scraper.py` | Scene, performer and series parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/teamskeet.py` | yt-dlp extractor (`TeamSkeetIE`) for the free public trailer. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/movies/<slug>`.
- `sceneByName` — `/search?filter=<query>` video cards.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL` — `/models/<slug>` profile pages, including the biography,
  hair, ethnicity, nationality mapped to a country code, measurements, height,
  weight and birthdate when present.
- `performerByName` — resolves a model name to `/models/<slug>` and falls back
  to the site sitemap for alternate slugs.
- `performerByFragment` — fetches a model URL or looks up the name.
- `groupByURL` — `/series/<slug>` collection pages as Stash groups.

Scene fields include title, code, date, image, details, studio (the series
brand with its `/series/<slug>` URL), performers and tags. Duration is omitted
unless the page exposes it. Final scene, performer and group results embed
artwork as a data URI; search actions stay lightweight.

## yt-dlp

The full scene is members-only. The plugin resolves the embedded Cloudflare
Stream id through TeamSkeet's public stream endpoint and returns the HLS
qualities for the free trailer, each labelled `Free public trailer`.

```sh
yt-dlp 'https://www.teamskeet.com/movies/<slug>'
```

## Proxy

`TEAMSKEET_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs
are normalised to `socks5h://` / `socks4a://`. Outside the site's allowed
regions TeamSkeet redirects to its `/verify` funnel, so a proxy is required
from those networks; the scraper reports the redirect clearly instead of
scraping the verification page.

## Tests

```sh
python3 -m pytest -q
```

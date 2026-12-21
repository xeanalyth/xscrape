# Sinx scraper

Stash metadata scraper for **sinx.com**, a server-rendered adult marketplace
covering straight, bi and gay scenes.

Full videos are purchase-gated (Pay-Per-Video or All Access), so this is a
metadata-only package with no yt-dlp extractor. It never bypasses a paywall,
DRM or authentication.

## Files

| File | Purpose |
| --- | --- |
| `sinx.yml` | Stash script scraper definition. |
| `sinx_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, package and Stash action tests. |

## URL forms

- Scene: `https://www.sinx.com/<channel>/movie/<id>/<slug>`
  (the short `/<channel>/movie/<id>` URL also resolves)
- Performer: `https://www.sinx.com/girls/<id>-<slug>`
- Performer directory: `https://www.sinx.com/performer/<letter>`
- Scene search: `https://www.sinx.com/videos/all?searchWord=<query>`
  (optionally filtered with `sexualOrientation=0|1|2`)

Every scene URL carries a variable channel segment between the host and
`/movie/`, so the YAML routes any `sinx.com/` URL to the script and the script
validates the path before scraping.

## Stash actions

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes `/<channel>/movie/<id>/<slug>` pages. |
| `sceneByName` | Searches the straight, bi and gay catalogues and combines results. |
| `sceneByQueryFragment` | Uses a scene URL or searches by title. |
| `sceneByFragment` | Uses a scene URL, title or cleaned filename. |
| `performerByURL` | Scrapes `/girls/<id>-<slug>` profiles. |
| `performerByName` | Looks up names through the `/performer/<letter>` directory. |
| `performerByFragment` | Uses a performer URL or name lookup. |

## Fields

Scene pages supply the title, movie ID as `code`, canonical URL, date,
duration, full description, poster artwork, channel studio, linked performers
and tag links. Final scene and performer results embed artwork as a data URI
through the same request session, so Stash does not need a second fetch.
Scene-name search results are wrapped with `search_images_scraper.py`.

Performer pages supply the name, canonical URL and profile image. Sinx does
not publish biography, birthdate, country, height, weight, measurements, hair
or eye colour on performer profiles, so those fields are omitted rather than
guessed.

## Proxy

`SINX_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or lower
case), with `NO_PROXY` honoured. `curl` handles HTTP(S) proxies; a urllib
fallback covers hosts without `curl`. Pass `--proxy` to override for one run.

## CLI

```bash
python3 sinx_scraper.py scene 'https://www.sinx.com/<channel>/movie/<id>/<slug>'
python3 sinx_scraper.py search 'Scene title'
python3 sinx_scraper.py performer 'https://www.sinx.com/girls/<id>-<slug>'
python3 sinx_scraper.py performers 'Performer Name'
python3 sinx_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest scrapers/sinx/tests -q
```

## Limitations

- Full videos are purchase-gated; there is no public free stream and no
  yt-dlp extractor.
- Scene pages expose one poster and a screenshot gallery; Stash scenes use the
  poster, and the site has no separate gallery or group pages.
- Performer profiles have no biography or physical-attribute fields.

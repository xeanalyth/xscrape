# HotMovies scraper

Stash metadata scraper for **hotmovies.com**, the AdultEmpire video and clip
storefront.

Full clips and movies are purchase-gated (Pay Per Minute, Unlimited membership
or purchase), so this is a metadata-only package with no yt-dlp extractor. It
never bypasses a paywall, DRM or authentication.

## Files

| File | Purpose |
| --- | --- |
| `hotmovies.yml` | Stash script scraper definition. |
| `hotmovies_scraper.py` | Scene, group and performer parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, package and Stash action tests. |

## URL forms

- Scene (clip): `https://www.hotmovies.com/adult-clips/<id>/<slug>`
- Group (movie): `https://www.hotmovies.com/<id>/<slug>-porn-video.html`
- Performer: `https://www.hotmovies.com/<id>/<slug>-pornstar.html`
- Clip search: `https://www.hotmovies.com/adult-clips/search?q=<query>&sort=score`
- Performer search: `https://www.hotmovies.com/porn-star/search?q=<query>`

Movie and performer URLs start at the host root, before a numeric ID, so the
YAML routes those actions on `hotmovies.com/` and the script validates the path
shape before scraping.

## Stash actions

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes clip pages at `/adult-clips/<id>/<slug>`. |
| `sceneByName` | Searches clips through `/adult-clips/search`. |
| `sceneByQueryFragment` | Uses a clip URL or searches by title. |
| `sceneByFragment` | Uses a clip URL, title or cleaned filename. |
| `groupByURL` | Scrapes movie pages at `/<id>/<slug>-porn-video.html`. |
| `performerByURL` | Scrapes `/<id>/<slug>-pornstar.html` profiles. |
| `performerByName` | Searches performers through `/porn-star/search`. |
| `performerByFragment` | Uses a performer URL or name lookup. |

## Fields

Clip pages supply the title, clip ID as `code`, canonical URL, release date,
duration, poster frame, studio, linked performer and tag links from the
schema.org `VideoObject` JSON-LD, Open Graph metadata and attribute markup.

Movie pages supply the title, movie ID as `code`, synopsis, canonical URL,
release date, runtime, front cover, studio, cast links and categories. They map
to Stash groups.

Performer profiles supply the name, canonical URL, image, gender, aliases,
birthdate, height, weight, measurements, hair and eye colour, and biography
summary from the profile title, stats block and biography section.

Final scene, group and performer results embed artwork as a data URI through
the same request session, so Stash does not need a second fetch. Clip-name
search results are wrapped with `search_images_scraper.py`.

## Age gate and proxy

The site asks anonymous visitors to confirm they are 18+. On proxy egress the
simple confirmation cookie `ageConfirmed=true` satisfies the gate, and the
scraper sends it by default. If the site redirects to its third-party
AgeVerification flow instead, the scraper reports a clear error; supply a
verified browser cookie through `HOTMOVIES_COOKIE`/`HOTMOVIES_COOKIES` or pass
`--cookies` for one run.

`HOTMOVIES_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case), with `NO_PROXY` honoured. `curl` handles HTTP(S) proxies; a urllib
fallback covers hosts without `curl`. Pass `--proxy` to override for one run.

## CLI

```bash
python3 hotmovies_scraper.py scene 'https://www.hotmovies.com/adult-clips/<id>/<slug>'
python3 hotmovies_scraper.py search 'Scene title'
python3 hotmovies_scraper.py movie 'https://www.hotmovies.com/<id>/<slug>-porn-video.html'
python3 hotmovies_scraper.py performer 'https://www.hotmovies.com/<id>/<slug>-pornstar.html'
python3 hotmovies_scraper.py performers 'Performer Name'
python3 hotmovies_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest scrapers/hotmovies/tests -q
```

## Limitations

- Clips and full movies are purchase-gated; there is no public free stream and
  no yt-dlp extractor.
- Clip pages do not publish a synopsis beyond the category attributes, so clip
  `details` is omitted unless the page includes a description block.
- Performer profiles expose only a biography summary and the listed physical
  stats; tattoos and piercings are not recorded.

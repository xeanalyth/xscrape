# MAX.PORN scraper

Stash scene and performer metadata scraper and yt-dlp extractor for
**max.porn**. Scene pages publish a schema.org `VideoObject` JSON-LD block
plus a visible channel, model and tag row. Model pages live under
`/models/<slug>/` and title search uses `/search/?q=<query>`.

No matching community scraper was found in the installed community scraper
tree, so this package was added independently.

## Files

| File | Purpose |
| --- | --- |
| `maxporn.yml` | Stash script scraper definition. |
| `maxporn_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `yt_dlp_plugins/extractor/maxporn.py` | yt-dlp plugin (`MaxPornIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, Stash and yt-dlp plugin tests. |

## Actions

`sceneByURL`, `sceneByName`, `sceneByQueryFragment`, `sceneByFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

Scene results return the visible heading, canonical URL, upload date,
duration, artwork, description when it differs from the title, the channel as
studio, linked models as performers and the `/tags/` row as tags. Embed URLs
resolve through the embed page's canonical link to the full scene page. Model
pages return the name and profile URL; the page does not publish a biography
or avatar. Performer lookup tries the direct model slug first and falls back
to cast links on matching scene results.

MAX.PORN's search is strict, so long titles often return nothing verbatim.
The scraper retries with a capitalised/salient-word query and progressively
shorter meaningful-word queries, then matches the returned cards against the
requested title with the shared title scorer.

## yt-dlp

`MaxPornIE` reads the page's `VideoObject` JSON-LD and `<source>` tags for the
free MP4 renditions (360p, 480p and 720p on the tested scene), and resolves
embed URLs through the canonical scene link.

```sh
yt-dlp 'https://max.porn/videos/<id>/<slug>/'
```

## Proxy

Proxy order: `--proxy`, `MAXPORN_PROXY` (or `MAX_PORN_PROXY`), then
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper or lower case). `NO_PROXY` is
honoured.

## CLI

```bash
python3 maxporn_scraper.py scene 'https://max.porn/videos/<id>/<slug>/'
python3 maxporn_scraper.py search 'scene title'
python3 maxporn_scraper.py model 'https://max.porn/models/<slug>/'
python3 maxporn_scraper.py models 'Performer Name'
python3 maxporn_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest scrapers/maxporn/tests -q
```

Fixtures are recorded page fragments and tests never touch the network.

# ExtremeMoviePass scraper

Stash script scraper for the ExtremeMoviePass network: `extrememoviepass.com`,
`realporn.xxx`, `vidzflix.com` and its studio brand tours (All Those Boobs,
All Those Girlfriends, All Those Girls, All Those Moms, Amateur 18, Bang My
Boobies, Big Breast TV, Crazy Beauties, Crazy Monster Cock, Deep Throat, Flexi
Girls, Fuck Those Moms, Only Taboo, Wild Group SEX and the rest of the
catalogue).

## Contents

| Path | Purpose |
| --- | --- |
| `extrememoviepass.yml` | Stash script scraper definition. |
| `extrememoviepass_scraper.py` | Next.js page/search parser and `--stash` CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline package and extractor tests plus recorded fixtures. |
| `yt_dlp_plugins/extractor/extrememoviepass.py` | yt-dlp extractor for the signed HLS playlists. |

## Community check

Adopted from the installed community `ExtremeMoviePass` scraper as a rewrite
into the xscrape script conventions. The community copy declared
`sceneByURL`, `sceneByFragment` and `performerByURL`, using py_common's
kebab-case operations and the shared `KBProductions` module. It did not
declare `sceneByQueryFragment`, which Stash's `scrapeSingleScene` calls for a
scene fragment scrape, so Stash logged `scraper operation not supported` even
though `listScrapers` reported a `FRAGMENT` action. Its fragment handler also
printed `null` on a miss, which panics Stash.

This package implements every action with explicit `--stash <camelCase>`
arguments, declares both fragment actions, returns `{}` on a miss, and bundles
its own parser and tests. Disable the community copy before deploying; the
community directory is moved outside the Stash scrapers tree by
`python3 builder/community_check.py --package extrememoviepass --disable`.

## Supported actions

- `sceneByURL` — brand tours and umbrella sites at `<host>/videos/<slug>`, plus
  the retired `extrememoviepass.com/t7/scenes/<old-id>_vids.html` links.
- `sceneByName` — public scene search API.
- `sceneByFragment` — scene edit **Scrape** button; URL, legacy identifier or
  title search.
- `sceneByQueryFragment` — scene query dialog and `scrapeSingleScene`; URL,
  legacy identifier or title search.
- `performerByURL` — brand and umbrella model pages at `<host>/models/<slug>`.
- `performerByName` — public model search API.
- `performerByFragment` — model URL or exact/best name match.

Scene and model profiles are read from the Next.js `__NEXT_DATA__` payload.
The shared search APIs return lightweight results; a selected result is then
fetched as a full scene or performer.

## Brand and studio resolution

Scenes are shared across several tours, and `site_domain` on a scene object is
only one of the sites that sells it. For a brand host the host itself decides
the studio. On an umbrella host the scraper uses a lone non-umbrella domain
from `site_domains`, or falls back to the legacy file-name prefix when the
payload's description still carries it. Ambiguous umbrella scenes omit the
studio rather than guessing.

Some legacy brands only redirect to the hub or run another CMS; their scenes
and models are linked on the host they were scraped from instead.

## Media and yt-dlp

Scene pages are public, and the tokenize endpoint for each scene returns a
signed HLS master playlist with 240p through 1080p renditions covering the
full scene. `yt_dlp_plugins/extractor/extrememoviepass.py` reads that JSON and
hands the playlist to yt-dlp's native HLS handler, attaching title, date,
duration, description, thumbnail, cast and tags.

## Limitations

- Photo sets are membership-only: the photo listing redirects to the join page,
  so there are no gallery or image actions.
- Old tour links and downloader filenames resolve only when the legacy
  identifier matches a scene description in the search API. A miss returns
  `{}`.
- Model profiles expose only the fields the site publishes; pages without
  measurements, weight or birthdate simply omit those keys.

## Index discovery

`extrememoviepass_scraper.py --index` reads the latest scene links from
`https://extrememoviepass.com/videos` using the manifest `index_url`.

## Proxy

The scraper honours `EXTREMEMOVIEPASS_PROXY`, then the standard
`HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` variables in upper or lower case.
Requests go through `xscrape_common.web`, which uses `curl_cffi` when it is
available and falls back to urllib. No proxy credentials are stored in the
package.

## CLI

```sh
python3 extrememoviepass_scraper.py scene 'https://<host>/videos/<slug>'
python3 extrememoviepass_scraper.py search 'Scene title'
python3 extrememoviepass_scraper.py performer 'https://<host>/models/<model>'
python3 extrememoviepass_scraper.py performers 'Performer name'
echo '{"url":"https://<host>/videos/<slug>"}' | \
  python3 extrememoviepass_scraper.py --stash sceneByURL
```

## Tests

```sh
python -m pytest -q scrapers/extrememoviepass/tests
```

The tests use recorded Next.js pages, search responses and tokenize JSON and
make no network requests.

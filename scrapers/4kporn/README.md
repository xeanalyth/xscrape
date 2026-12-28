# 4kPorn.XXX (KVS)

Stash script scraper for 4kporn.xxx. Scene metadata comes from the page's KVS
`flashvars` block and server-rendered Pornstars, category, tag, duration and
date rows. Model pages live under `/models/<slug>/` and title search uses
`/search/<query>/`. The parser, HTTP and proxy handling and the Stash fragment
wiring live in the shared [`_xscrape_kvs`](../_xscrape_kvs) runtime; this
package owns the site YAML, manifest and entry point.

Every page answers a Cloudflare challenge to a plain HTTP client, so requests
use `curl_cffi` Chrome TLS impersonation first and fall back to FlareSolverr or
Byparr. The solver clearance cookies are stored and replayed on the same proxy
route, so later requests bypass the solver. Configure `KVS_FLARESOLVERR_URL`
(or `FLARESOLVERR_URL`); the KVS packages also accept `USE_SOLVER=byparr`.
`KVS_IMPERSONATE` overrides the browser profile (default `chrome`).

Scene results return the title, canonical URL, upload date, duration, poster,
description when the page has one, linked Pornstars and the combined
category/tag list. Scenes without linked Pornstars have no cast. The uploader
is a site member and is not mapped to a studio. Model pages return the name,
profile URL, image, country, height and weight, plus hair/eye colour and bio
when present.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run. The KVS family's yt-dlp extractor (`FourKPornIE`) covers the free MP4
sources through the same solver configuration.

## Tests

```sh
python -m pytest scrapers/4kporn/tests scrapers/_xscrape_kvs/tests -q
```

# OK.XXX (KVS)

Stash script scraper for ok.xxx. The site runs a KVS-style KernelTeam template:
scene pages publish title, description, duration, date, performers, tags and
channel through a schema.org `VideoObject` JSON-LD block and a server-rendered
info block; model pages live under `/models/<slug>/`. The parser, HTTP and proxy
handling, site search and Stash fragment wiring live in the shared
[`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site YAML,
manifest and entry point.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

Scene URLs use the numeric id (`https://ok.xxx/video/<id>/`) or the embed form
(`https://ok.xxx/embed/<id>`); both resolve to the canonical scene page. The
yt-dlp `OkXxxIE` extractor exposes the 360p, 480p and 720p MP4 sources.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/okxxx/tests scrapers/_xscrape_kvs/tests/test_okxxx.py scrapers/_xscrape_kvs/tests/test_okxxx_yt_dlp.py -q
```

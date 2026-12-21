# Gay0Day (KVS)

Stash script scraper for gay0day.com. The site runs a KVS template: scene pages
publish title, thumbnail, duration, upload date and description in OpenGraph
and a schema.org `VideoObject` JSON-LD block, categories and tags in linked
info rows, and the MP4 player source in a `<video>` element. Model pages live
under `/models/<slug>/` and title search runs through `/search/?q=<query>`.
The parser, HTTP and proxy handling, site search and Stash fragment wiring live
in the shared [`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the
site YAML, manifest and entry point.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

Scene URLs use `/videos/<id>/<slug>/`. Scene pages do not expose cast links, so
performers are not set on scenes; model pages still supply performer name,
image and profile details. The yt-dlp `Gay0DayIE` extractor resolves the direct
MP4 source from the page (falling back to the JSON-LD `contentUrl`).

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/gay0day/tests scrapers/_xscrape_kvs/tests/test_gay0day.py -q
```

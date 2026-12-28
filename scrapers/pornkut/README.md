# PORNKUT (KVS)

Stash script scraper for pornkut.com. The site runs Kernel Video Sharing
(KVS): scene pages carry the title, categories, tags and cast in a `flashvars`
block and the upload date and duration in schema.org `VideoObject` JSON-LD.
Model pages live under `/models/<slug>/` and title search uses
`/search/?q=<query>`. The parser, HTTP and proxy handling and the Stash
fragment wiring live in the shared [`_xscrape_kvs`](../_xscrape_kvs) runtime;
this package owns the site YAML, manifest and entry point.

Scene results return the title, canonical URL, upload date, duration, poster,
linked models and the combined category/tag list. Embed URLs are resolved
through their canonical scene link for full metadata. Model pages only expose
the name and profile URL, so no image or biography is returned. No existing
community scraper was found.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run. The KVS family's yt-dlp extractor (`PornkutIE`) covers the free MP4
sources.

## Tests

```sh
python -m pytest scrapers/pornkut/tests scrapers/_xscrape_kvs/tests -q
```

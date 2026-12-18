# inXXX (KVS)

Stash script scraper for inxxx.com. Scene and performer metadata come from the
page's KVS `flashvars` block and server-rendered markup. The parser, HTTP and
proxy handling and the Stash fragment wiring live in the shared
[`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site YAML,
manifest and entry point.

Scene URLs use `/v/<slug>.xxx-video` or `/embed/<id>`. Models live at
`/pornstars/<slug>`, and search results at `/s/<query>/`.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/inxxx/tests -q
```

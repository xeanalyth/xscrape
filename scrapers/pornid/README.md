# PornID (KVS)

Stash script scraper for pornid.xxx and its pornid.tv mirror. Scene and
performer metadata come from the page's KVS `flashvars` block, the `VideoObject`
JSON-LD and the server-rendered info rows, including the channel studio,
performers, categories, duration and upload date. Model pages live under
`/pornstars/<slug>/` and title search uses `/search/<query>/`. The parser, HTTP
and proxy handling and the Stash fragment wiring live in the shared
[`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site YAML,
manifest and entry point.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/pornid/tests scrapers/_xscrape_kvs/tests/test_pornid.py -q
```

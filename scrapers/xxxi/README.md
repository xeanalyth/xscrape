# XXXi.PORN (KVS)

Stash script scraper for xxxi.porn. Scene and performer metadata come from the
page's KVS `flashvars` block and server-rendered markup. The parser, HTTP and
proxy handling and the Stash fragment wiring live in the shared
[`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site YAML,
manifest and entry point.

Scene URLs use `/video/<id>` or `/embed/<id>`. Models live at
`/model/<slug>`, search results at `/search/<query>/`. The language subdomains
(for example `zh.xxxi.porn`) share the same layout and are routed to this
scraper.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/xxxi/tests -q
```

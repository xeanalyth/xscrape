# RAT.XXX (KVS)

Stash script scraper for rat.xxx. Scene and performer metadata come from the
page's KVS `flashvars` block and server-rendered markup, including the
description when present and the scene's channel/author as the studio. The
parser, HTTP and proxy handling and the Stash fragment wiring live in the
shared [`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site
YAML, manifest and entry point.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/ratxxx/tests -q
```

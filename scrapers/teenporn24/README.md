# TeenPorn24 (KVS)

Stash script scraper for teenporn24.net and its mac.teenporn24.net host alias.
Scene metadata comes from the page's KVS `flashvars` block and server-rendered
model, category, site, duration and date rows. Model pages live under
`/models/<slug>/` and title search uses `/search/?q=`. The parser, HTTP and
proxy handling and the Stash fragment wiring live in the shared
[`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site YAML,
manifest and entry point.

Scene results return both the canonical `teenporn24.net` URL and the
`mac.teenporn24.net` alias so either URL is recorded.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/teenporn24/tests -q
```

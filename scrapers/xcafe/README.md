# xCafe (KVS)

Stash script scraper for xcafe.com. The site runs a KVS-style KernelTeam
template: scene pages publish title, description, duration, date, cast,
categories and channel through schema.org microdata plus a `pageContext` block,
and model pages live under `/models/<slug>/`. The parser, HTTP and proxy
handling, site search and Stash fragment wiring live in the shared
[`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site YAML,
manifest and entry point.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

Scene URLs use the numeric id (`https://xcafe.com/<id>/`) or the embed form
(`https://xcafe.com/embed/<id>/`); both resolve to the canonical scene page.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run.

## Tests

```sh
python -m pytest scrapers/xcafe/tests scrapers/_xscrape_kvs/tests/test_xcafe.py -q
```

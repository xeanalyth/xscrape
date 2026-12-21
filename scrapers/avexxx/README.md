# AveXXX (gtube)

Stash script scraper for avexxx.com. AveXXX migrated from a KVS layout to a
gtube-rendered tube: scene pages are `/watch/<slug>_<id>`, search is a GET to
`/search/<query>`, and uploader profiles live at `/members/<id>`. Scenes expose
the title, poster image, relative upload age, categories/tags and uploader.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment` and
`performerByURL`. The site has no member directory or member search, so there
is no `performerByName` or `performerByFragment` action.

## Settings

Requests honour `AVEXXX_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY`
(upper or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for
one run.

## Tests

```sh
python -m pytest scrapers/avexxx/tests -q
```

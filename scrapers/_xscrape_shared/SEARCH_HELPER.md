# Search image strip helper

Stash downloads every image returned by `sceneByName`. Search results are only
used to choose one scene, and the chosen result is fetched again by
`sceneByQueryFragment` with its full image. Downloading dozens of thumbnails
first is wasted work and can push a name scrape past Stash's 60-second scraper
timeout, especially through a proxy.

`search_images_scraper.py` is a tiny wrapper used by the script-based
`sceneByName` actions in this collection:

```yaml
sceneByName:
  action: script
  script:
    - python3
    - ../_xscrape_shared/search_images_scraper.py
    - some_scraper.py
    - --stash
    - sceneByName
```

It runs the child unchanged and, for `sceneByName` only, removes `image` and
`images` fields from the JSON result. The operation is read from the argument
following `--stash`, so trailing options such as `--site <key>` do not hide it.
YAML-based search scrapers simply omit their `Image` field instead.

The helper ships in the `_xscrape_shared` package, which every xscrape package
requires through `resolve_requires()`. It is installed at
`<scrapers>/xscrape/_xscrape_shared/search_images_scraper.py`, so the
`../_xscrape_shared/...` path above works from any site package directory. It
has no YAML and does not appear as a scraper.

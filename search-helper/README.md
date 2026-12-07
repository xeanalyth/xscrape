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
    - ../search-helper/search_images_scraper.py
    - some_scraper.py
    - --stash
    - sceneByName
```

It runs the child unchanged and, for `sceneByName` only, removes `image` and
`images` fields from the JSON result. YAML-based search scrapers simply omit
their `Image` field instead.

The helper is installed as its own Stash `me/search-helper` directory but has
no YAML, so it does not appear as a scraper.

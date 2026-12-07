# Pornhub scraper

Local Stash scraper for Pornhub.

## Fixes

- `sceneByQueryFragment` no longer uses `queryURL: "{url}"`, which failed during
  fragment scraping with `Get "%7Burl%7D"` when no URL was present.
- It now searches by the fragment title through the existing Pornhub search
  helper and returns the first result.
- `sceneByURL` and `sceneByFragment` remain XPath-based.

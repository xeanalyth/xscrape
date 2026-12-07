# Sugar Daddy Porn scraper

Local SugarDaddyPorn JSON scraper.

## Fixes

- Removed the yearless `dateRelease` field from search results, which caused
  repeated `parseDate: Jan 02 2006` warnings.
- `sceneByQueryFragment` now searches by title instead of leaving a literal
  `{url}` in the query when Stash calls it without a URL.

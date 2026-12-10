# StepRoleplay package

Stash metadata scraper and yt-dlp extractor for `steproleplay.com`.

## Files

```text
steproleplay/
  steproleplay.yml                  # Stash scraper definition
  steproleplay_scraper.py           # Stash script scraper + standalone CLI
  manifest                          # Stash package manifest
  yt_dlp_plugins/extractor/steproleplay.py
  tests/
```

## Stash actions

| Action | What it does |
| --- | --- |
| `sceneByURL` | Reads the scene's schema.org `VideoObject` JSON-LD: title, description, cover, duration, upload date, model and tags. Accepts canonical `/videos/<id>/<slug>/` and `/video/<slug>/` links. |
| `sceneByName` | Parses the client-side lunr index (`/css/lunr-search-all.js`), scores its titles and returns the best full scene fragments. |
| `sceneByQueryFragment` | Uses the fragment URL when present, otherwise the title through `sceneByName`. |
| `performerByURL` | Reads a `/models/89glwc/<slug>/` tag page and returns the model name. |
| `performerByName` | Builds the tag URL from the name (`/models/89glwc/<name-slug>/`) and verifies it. |
| `performerByFragment` | Uses the fragment URL when present, otherwise the name. |

The site's `/search/?q=` page is empty because search runs entirely against the
embedded lunr index. The scraper downloads that index once per search, matches
titles, and resolves the top results from their `/video/<slug>/` URLs.

## Media

Scene pages expose an HLS manifest in JSON-LD (`embedUrl`/`contentURL`), but
the on-page player is injected by an ad SDK. During development every sampled
manifest URL on `cdn1.steproleplay.com` returned HTTP 404, so the yt-dlp
extractor reports the failing URL together with the underlying HTTP error
instead of pretending to have formats. The live test marks the yt-dlp half as
skipped until the CDN works again. Metadata scraping is unaffected.

## Tests

```bash
python3 -m pytest steproleplay/tests -q
```

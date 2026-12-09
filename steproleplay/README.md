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
| `sceneByURL` | Reads the scene's schema.org `VideoObject` JSON-LD: title, description, cover, duration, upload date, model and tags. |
| `performerByURL` | Reads a `/models/89glwc/<slug>/` tag page and returns the model name. |
| `performerByName` | Builds the tag URL from the name (`/models/89glwc/<name-slug>/`) and verifies it. |
| `performerByFragment` | Uses the fragment URL when present, otherwise the name. |

There is no `sceneByName`: the site's search is a client-side lunr index, so
the server returns an empty `/search/?q=` page for every query.

## Media

Scene pages expose an HLS manifest in JSON-LD (`embedUrl`/`contentURL`), but
the on-page player is injected by an ad SDK. During development every sampled
manifest URL on `cdn1.steproleplay.com` returned HTTP 404, so the yt-dlp
extractor reports that error without pretending to have formats. The live test
marks the yt-dlp half as skipped until the CDN works again. Metadata scraping
is unaffected.

## Tests

```bash
python3 -m pytest steproleplay/tests -q
```

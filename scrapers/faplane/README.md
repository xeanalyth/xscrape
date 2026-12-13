# Faplane scraper

Stash metadata scraper for **faplane.com**.

## Files

| File | Purpose |
| --- | --- |
| `faplane.yml` | Stash YAML scraper. |
| `faplane_scraper.py` | Scene and performer JSON-API scraper used by the YAML script actions. |
| `yt_dlp_plugins/extractor/faplane.py` | Local yt-dlp extractor for scene links. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline scene, performer and yt-dlp tests. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>/` pages.
- `sceneByName` — `/search?q=<text>` results.
- `sceneByFragment` / `sceneByQueryFragment` — a fragment URL, or a title
  lookup when the fragment has no URL.
- `performerByURL` — `/model/<slug>` profiles.
- `performerByName` — model lookup by name through the public model API and
  model index.
- `performerByFragment` — resolves a performer fragment URL or name with the
  same model lookup.

Scene fields come from the public `/api/v1/videos/<slug>` endpoint, with the
page's schema.org `VideoObject` JSON-LD as a fallback: title, date, image, code,
URL, details, duration, tags and a fixed `Faplane` studio.

Performer fields come from the public `/api/v1/models/<slug>` endpoint, with a
fallback to the server-rendered profile page. Available fields are name, profile
URL, image (avatar or cover URL when the site has one), bio/details, gender,
country, ethnicity, hair and eye colour, height, weight, measurements, fake
tits, tattoos, piercings and career start/end. The API does not expose aliases,
so the performer fragment has no alias list.

Supported profile URL forms are `https://faplane.com/model/<slug>` and
`/model/<slug>/` (with or without a trailing slash). Scene pages do not link
their models and the video API's `performers` list is always empty. The scene
scraper therefore resolves model names mentioned in the scene title or
description and attaches them only when the model API returns an exact name
match. Faplane descriptions usually name the talent, so most studio scenes pick
up their performers this way; scenes with an anonymised description do not.

## yt-dlp extractor

`yt_dlp_plugins/extractor/faplane.py` handles `faplane.com/video/<id>/<slug>`.
Faplane scenes are free and served from its own CDN, so yt-dlp's generic HTML5
extractor could already download the `source.mp4`; this extractor adds the real
title (instead of a filename-derived one), the duration, the upload date and
the poster thumbnail from the public `/api/v1/videos/<slug>` JSON. When the API
is unavailable it falls back to the scene page's schema.org `VideoObject`,
OpenGraph tags and `<video>` element. Paid or removed scenes raise a normal
"no video source" error instead of falling through to the generic extractor.

```bash
yt-dlp --simulate 'https://faplane.com/video/<id>/<slug>/'
```

There is no bundled official faplane extractor, so this plugin is the only IE
for the site.

## Tests

```bash
python3 -m pytest tests/
```

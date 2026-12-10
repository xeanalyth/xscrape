# Faplane scraper

Stash metadata scraper for **faplane.com**.

## Files

| File | Purpose |
| --- | --- |
| `faplane.yml` | Stash YAML scraper. |
| `faplane_scraper.py` | Scene and performer JSON-API scraper used by the YAML script actions. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline scene and performer tests. |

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

## Tests

```bash
python3 -m pytest tests/
```

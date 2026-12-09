# Faplane scraper

Stash metadata scraper for **faplane.com**.

## Files

| File | Purpose |
| --- | --- |
| `faplane.yml` | Stash YAML scraper. |
| `faplane_scraper.py` | Performer JSON-API scraper used by the YAML script actions. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline XPath/fixture tests. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>/` pages.
- `sceneByName` — `/search?q=<text>` results.
- `sceneByQueryFragment` — selected search result URL.
- `performerByURL` — `/model/<slug>` profiles.
- `performerByName` — model lookup by name through the public model API and
  model index.
- `performerByFragment` — resolves a performer fragment URL or name with the
  same model lookup.

Scene fields come from the page's schema.org `VideoObject` JSON-LD and the
visible category links: title, date, image, code, URL, tags and a fixed
`Faplane` studio. Stash's XPath scene schema does not expose a Duration field,
so duration is not returned by the Stash scraper even though the page provides
it.

Performer fields come from the public `/api/v1/models/<slug>` endpoint, with a
fallback to the server-rendered profile page. Available fields are name, profile
URL, image (avatar or cover URL when the site has one), bio/details, gender,
country, ethnicity, hair and eye colour, height, weight, measurements, fake
tits, tattoos, piercings and career start/end. The API does not expose aliases,
so the performer fragment has no alias list.

Supported profile URL forms are `https://faplane.com/model/<slug>` and
`/model/<slug>/` (with or without a trailing slash). Scene pages do not link
their models, so scene performers are deliberately not populated. Performer
actions only resolve profile URLs or names; they are not attached to scenes.

## Tests

```bash
python3 -m pytest tests/
```

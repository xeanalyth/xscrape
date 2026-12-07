# PornOne scraper

Stash metadata scraper for **pornone.com** scenes and performers, plus a small
standalone CLI. It uses one Python file and requires no third-party packages.

## Files

| File | Purpose |
| --- | --- |
| `pornone.yml` | Stash scraper definition (script actions). |
| `pornone_scraper.py` | Parser, CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and trimmed fixtures. |

Install `pornone.yml` and `pornone_scraper.py` together in the Stash scrapers
directory (or make the `script:` path absolute in the YAML).

## Actions

- `sceneByURL` — legacy `pornone.com/myvideo/...` and `pornone.com/embed/...`
  URLs, plus canonical `/<category>/<slug>/<id>/` scene URLs. Metadata comes
  from the page's schema.org `VideoObject` JSON-LD block, the category/tag
  links, the `star*` performer links and the uploader block.
- `sceneByQueryFragment` — re-reads the URL selected in the query dialog.
- `sceneByName` — searches `pornone.com/search?q=` and returns scene cards.
- `sceneByFragment` — cleans the filename, searches by title, then fetches the
  best match's full page for performers/tags/studio.
- `performerByURL` — pages are `/<name>-porn-videos-<id>/`; the URL matcher
  therefore uses the `-porn-videos-` substring.
- `performerByName` — first checks the cast of matching scenes, then walks the
  site's A-Z performer index.
- `performerByFragment` — uses the fragment URL when present, otherwise the
  name search.

## Fields

Scene: title, details, date, image, URL, duration, uploader-as-studio,
performers and categories/tags. Performer: name, image, aliases, birthdate,
country, ethnicity, hair/eye colour, height (cm), weight (kg), measurements,
tattoos, piercings, fake tits and biography.

PornOne does not expose a separate production-studio field on scene pages; the
uploader is used for `studio`. Some older scenes have no performer links.

## CLI

```bash
python3 pornone_scraper.py scene https://pornone.com/myvideo/example/278298257/
python3 pornone_scraper.py search "Lilly James"
python3 pornone_scraper.py performer https://pornone.com/lisa-ann-porn-videos-10/
python3 pornone_scraper.py performers "Lisa Ann"
python3 pornone_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest tests -q
```

The tests use trimmed HTML fixtures and never touch the network.

## Limitations

- PornOne paginates its A-Z performer index. `performerByName` first tries the
  cast of matching scenes, which usually avoids many index requests, then caps
  the index walk.
- The site can change its markup without notice; the parser falls back between
  JSON-LD and Open Graph metadata where possible.

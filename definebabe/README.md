# DefineBabe scraper

Stash metadata scraper for **definebabe.com** scenes and models.

## Files

| File | Purpose |
| --- | --- |
| `definebabe.yml` | Stash script scraper. |
| `definebabe_scraper.py` | Parser, CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest for the script scraper. |
| `tests/` | Offline tests and trimmed fixtures. |

## Actions

The scraper provides `sceneByURL`, `sceneByQueryFragment`, `sceneByName`,
`sceneByFragment`, `performerByURL`, `performerByName` and
`performerByFragment`, plus scene duration.

- Scene URL: `definebabe.com/video/<id>/<slug>/`
- Model URL: `definebabe.com/models/<dir>/<name>/`
- Search: `definebabe.com/search/?q=<query>`

## Fields

Scene: title, details, image, URL, paysite (studio), pornstars (performers),
tags and duration. DefineBabe does not publish a
reliable scene release date: its `og:video:release_date` is usually
`0000-00-00`, so date is omitted when that placeholder is present.

Performer: name, image, aliases, birthdate, country, height (cm), weight (kg),
measurements and bio, where the profile provides them. Many profiles are
sparse; values shown as "Unknown" are omitted. The site's fake
`January 1, 1960` birthdate placeholder is ignored.

## CLI

```bash
python3 definebabe_scraper.py scene https://www.definebabe.com/video/2us2/example/
python3 definebabe_scraper.py search "Miley Miles"
python3 definebabe_scraper.py performer https://www.definebabe.com/models/lw32/Miley-Miles/
python3 definebabe_scraper.py performers "Miley Miles"
python3 definebabe_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest tests -q
```

The tests exercise the script parsers and Stash actions with monkeypatched
HTTP, and also load the YAML to check its actions and script paths. They never
touch the network.

## Limitations

- DefineBabe does not expose a model-search endpoint separate from scene search;
  `performerByName` collects matching model links from search result cards.

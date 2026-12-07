# DefineBabe scraper

Stash metadata scraper for **definebabe.com** scenes and models.

## Files

| File | Purpose |
| --- | --- |
| `definebabe.yml` | Pure-XPath scraper (recommended install). |
| `definebabe-script.yml` | Optional script alternative; install **instead of** `definebabe.yml`. |
| `definebabe_scraper.py` | Parser, CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest for the pure-XPath scraper plus the optional script. |
| `tests/` | Offline tests and trimmed fixtures. |

Install **one** of `definebabe.yml` or `definebabe-script.yml`, not both: they
declare the same URLs and Stash will report a scraper conflict. Keep
`definebabe_scraper.py` beside the script YAML (or use an absolute path).

## Actions

Both variants provide `sceneByURL`, `sceneByQueryFragment`, `sceneByName`,
`sceneByFragment`, `performerByURL` and `performerByName`. The script variant
additionally provides `performerByFragment` and scene duration.

- Scene URL: `definebabe.com/video/<id>/<slug>/`
- Model URL: `definebabe.com/models/<dir>/<name>/`
- Search: `definebabe.com/search/?q=<query>`

## Fields

Scene: title, details, image, URL, paysite (studio), pornstars (performers) and
tags. The script variant also returns duration. DefineBabe does not publish a
reliable scene release date: its `og:video:release_date` is usually
`0000-00-00`, so date is omitted when that placeholder is present.

Performer: name, image, aliases, birthdate, country, height (cm), weight (kg),
measurements and bio, where the profile provides them. Many profiles are
sparse; values shown as "Unknown" are omitted. The site's fake
`January 1, 1960` birthdate placeholder is ignored.

## Which YAML should I install?

- Prefer `definebabe.yml` for the normal Stash UI. It is read directly by Stash
  and needs no Python process.
- Use `definebabe-script.yml` if you need scene duration, model height/weight
  conversion or `performerByFragment`. The script also has stronger filename
  cleanup and exact-title matching for auto-tagging.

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
HTTP, and also load the pure YAML to check its actions, selectors and filename
regexes. They never touch the network.

## Limitations

- Pure-XPath scene scrapers cannot return `Duration` (Stash does not expose a
  scene Duration field to mapped scrapers); use the script variant for that.
- DefineBabe does not expose a model-search endpoint separate from scene search;
  `performerByName` collects matching model links from search result cards.

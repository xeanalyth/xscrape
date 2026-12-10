# YouPorn package

Script scraper for **YouPorn** (`youporn.com`), covering scenes and performers.

## Contents

| Path | Purpose |
| --- | --- |
| `youporn.yml` | Stash script scraper definition. |
| `youporn_scraper.py` | Parser and `--stash` CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline tests plus saved scene, performer and search pages. |

## Why this local scraper exists

The community `YouPorn.yml` declared `sceneByQueryFragment` with
`queryURL: "{url}"`. Stash sends a title-only query fragment without a `url`
key, so the literal `%7Burl%7D` was requested and the scrape failed with
`unsupported protocol scheme ""`. It also only exposed scene fields through
XPath, with no performer support.

This package follows the xscrape conventions: explicit
`--stash <camelCaseOperation>` operations, both fragment operations, scene
search by title and full performer actions.

## What it scrapes

Scenes (`youporn.com/watch/<id>/`):

| Source | Output |
| --- | --- |
| `VideoObject` JSON-LD `name` | `title` |
| `VideoObject` `description` | `details` |
| `VideoObject` `uploadDate` | `date` |
| `VideoObject` `duration` (`PT…S`) | `duration` |
| `ImageObject` `contentUrl` | `image` |
| `submitByLink` anchor | `studio.name` |
| `/pornstar/` links in the categories wrapper | `performers` (with URL) |
| `channel-performer` label (no link, e.g. gay catalogue) | `performers` (name only) |
| `category/` and `porntags/` links | `tags` (normalised) |
| `og:url` | `urls` |

Performers (`youporn.com/pornstar/<slug>/`): `li.info-stat` pairs supply name,
aliases (`Performer AKA`), birthdate, birth place (country), ethnicity, hair,
measurements, height (converted to cm), weight, tattoos, career length, breast
type and the avatar.

Fragments:

- `sceneByFragment` / `sceneByQueryFragment` use a watch URL, a numeric id from
  the filename, or a title search (`/search/?query=`). The best title match must
  score at least 0.5.
- `performerByFragment` / `performerByName` use a performer URL, otherwise the
  name is slugified and the page is verified against the requested name.

A miss returns `{}` rather than `null`, so the Scrape Orchestrator can filter it
out without tripping Stash's null-output panic.

## Proxy

The scraper honours `YOUPORN_PROXY`, then the standard `HTTPS_PROXY`,
`HTTP_PROXY` and `ALL_PROXY` variables (upper or lower case).

## yt-dlp

No local extractor is shipped: yt-dlp's bundled `YouPorn` extractor works for
this site. Verified on 2026-12-11 with `YTDLP_NO_PLUGINS=1` against
`https://www.youporn.com/watch/14691129/` (`YouPorn | 14691129 | 720 | 720p`).
Re-check if YouPorn changes its player; if the bundled extractor regresses,
adopt it as a local plugin.

## Tests

```sh
python -m pytest -q youporn/tests
```

The tests load saved scene, performer and search pages and make no network
requests.

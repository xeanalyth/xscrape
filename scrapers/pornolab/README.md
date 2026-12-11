# PornoLab package

Script scraper for **PornoLab** (`pornolab.net`) release topics, covering both
the scene and group actions.

## Contents

| Path | Purpose |
| --- | --- |
| `pornolab.yml` | Stash script scraper definition. |
| `pornolab_scraper.py` | Parser and `--stash` CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline tests plus saved release and pack topic pages. |

## Why this local scraper exists

The community `PornoLab` package declared `sceneByURL`, `sceneByFragment` and
`groupByURL` through py_common's kebab-case operations. Stash's
`scrapeSingleScene` calls `sceneByQueryFragment`, which the community copy did
not declare, so the Scrape Orchestrator fallback tier logged
`scraper operation not supported` for every scene it reached. Its fragment
handler also returned `null` on a miss, which panics Stash's
`scrapeSingleScene`.

This package follows the xscrape conventions: explicit
`--stash <camelCaseOperation>` operations, both fragment operations, and `{}`
instead of `null` on a miss.

## What it scrapes

PornoLab is a tracker. Each `viewtopic.php?t=<id>` page opens with one release
post whose metadata is a series of `span.post-b` label/value pairs in Russian:

| Post field | Scene / group output |
| --- | --- |
| Title text before the first label | `title` / `name` |
| `Описание` | `details` / `synopsis` |
| `Год производства`, `Годы производства` | `date` (`YYYY-01-01`) |
| `Продолжительность` | `duration` (seconds) |
| `Студия` | `studio.name` |
| `Студийный код фильма` | `code` |
| `Режиссер` | `director` |
| `Подсайт и сайт` | `urls` |
| `Жанр` | `tags` (normalised with `xscrape_common.tags`) |
| `В ролях`, `Имя актрисы` | `performers`, with `(as Alias)` aliases |
| First `var.postImg` image | `image` / `front_image` |

Square-bracket groups in `В ролях` are per-scene attributes (for example
`Anal`, `DP`) and are dropped from performer names, not treated as aliases.

The same topic is returned as a group by `groupByURL` (Stash has no group
fragment action); the topic's collection or pack becomes the group name.

## Limitations

- PornoLab's tracker search requires a logged-in session, so there is no
  `sceneByName` or `groupByName`. `sceneByFragment` and `sceneByQueryFragment`
  only work when Stash supplies a topic URL; a title-only fragment returns
  `{}`.
- PornoLab has no performer pages, so no performer actions are declared.
- The site has no public media endpoint: release content is behind the
  tracker's `.torrent` downloads and login, so no yt-dlp extractor is shipped.

## Proxy

`pornolab.net` is reachable from this host through the configured HTTP proxy.
The scraper honours `PORNOLAB_PROXY`, then the standard `HTTPS_PROXY`,
`HTTP_PROXY` and `ALL_PROXY` variables (upper or lower case). SOCKS proxies
are rejected because the urllib transport cannot use them.

## Tests

```sh
python -m pytest -q pornolab/tests
```

The tests load a saved single-film release page and a saved multi-part pack
page, both stored as `windows-1251` (the site's charset), and make no network
requests.

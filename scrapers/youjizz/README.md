# YouJizz package

Script scraper for **YouJizz** (`youjizz.com`) scene metadata.

## Contents

| Path | Purpose |
| --- | --- |
| `youjizz.yml` | Stash script scraper definition. |
| `youjizz_scraper.py` | Parser and `--stash` CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline tests plus saved scene, embed and search pages. |

## What it scrapes

Scene pages (`/videos/<slug>-<id>.html`):

| Source | Output |
| --- | --- |
| `VideoObject` JSON-LD `name` | `title` |
| `VideoObject` `description` | `details` |
| `VideoObject` `uploadDate` | `date` |
| `VideoObject` `duration` (`PT…S`) | `duration` |
| `VideoObject` `thumbnailUrl` / `og:image` | `image` |
| `VideoObject` `url` | `urls` |
| `div.tag-list` `/tags/` links | `tags` (normalised, camel-case compounds split, deduplicated) |

Fragments:

- `sceneByURL` and `sceneByFragment` accept a watch URL.
- `/videos/embed/<id>` URLs are resolved by reading the embed page title and
  finding the matching scene in the site search.
- `sceneByName` and title-only `sceneByQueryFragment` use
  `/search/<query>-1.html`; the best title match must score at least 0.5.
- A bare id in a filename is treated as an embed id and resolved the same way.

A miss returns `{}` rather than `null`, so the Scrape Orchestrator can filter it
out without tripping Stash's null-output panic.

## Limitations

- YouJizz no longer exposes usable performer profiles: `/pornstars` renders an
  empty directory and scene pages do not link models. The performer name is
  often only present as a tag. No performer actions are declared.
- Scene pages carry no studio/channel field, so no studio is returned.
- There is no group or gallery page structure worth scraping, so those actions
  are not declared.

## Proxy

The scraper honours `YOUJIZZ_PROXY`, then the standard `HTTPS_PROXY`,
`HTTP_PROXY` and `ALL_PROXY` variables (upper or lower case). Transient
HTTP 403/429/503 responses are retried with short backoff and, when
`curl_cffi` is installed, a browser-impersonated request.

## yt-dlp

yt-dlp ships an official `YouJizzIE` extractor, so no local plugin is included.
It is re-checked whenever a live extraction is reported; if it regresses,
adopt it as a local plugin under the community-scraper standing order.

## Tests

```sh
python -m pytest -q youjizz/tests
```

The tests load saved scene, embed and search pages and make no network
requests.

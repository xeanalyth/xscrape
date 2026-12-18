# PornTry package

Stash scene scraper for **porntry.com**.

## What it extracts

- title and code
- poster image
- performers from `/models/` links
- performer profiles from `/models/<slug>/` (name and image)
- categories/tags from `/categories/` links
- site/studio when the page provides a non-empty Site link
- search cards with title, duration, image and models

PornTry video pages do not expose a useful date, description or target duration,
so those fields are omitted rather than guessed.

## URLs

- Scenes: `https://www.porntry.com/videos/<id>/<hash>/`
- Models: `https://www.porntry.com/models/<slug>/`
- Search: `https://www.porntry.com/search/<query>/1/`

## Stash actions

- `sceneByURL`, `sceneByName`, `sceneByFragment` and
  `sceneByQueryFragment`.
- `performerByURL` for model pages.
- `performerByName` from model links in search results.
- `performerByFragment` for a selected model URL or name.

## CLI

```bash
python3 porntry_scraper.py scene 'https://www.porntry.com/videos/<id>/<hash>/'
python3 porntry_scraper.py search "Lucianna Tahnee Rebel Girls"
python3 porntry_scraper.py batch urls.txt --out scenes.jsonl
```

Stash mode:

```bash
echo '{"url":"https://www.porntry.com/videos/<id>/<hash>/"}' \
  | python3 porntry_scraper.py --stash sceneByURL
```

## Proxy

`PORNTRY_PROXY`, then the standard `HTTPS_PROXY` / `HTTP_PROXY` /
`ALL_PROXY` variables, upper or lower case.

## Tests

```bash
python3 -m pytest porntry/tests -q
```

## yt-dlp plugin

`yt_dlp_plugins/extractor/porntry.py` downloads the page's `get_file` MP4
qualities (480p/720p, plus HLS when present) and writes the title, poster,
cast, categories and uploader. It accepts `/videos/<id>/<hash>/`,
`/videos/<id>/` and `/embed/<id>` URLs. Each candidate rendition is probed
before yt-dlp selects a format, so a listed quality whose CDN object returns
404 is skipped in favour of a working lower quality.

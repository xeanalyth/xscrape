# Tubeon package

Stash scene and performer scraper for **tubeon.com**.

## What it extracts

- scene title and video code from `/<lang>/video/<id>/<slug>`
- poster from the HTML5 player
- source paysite as studio when the video has a `/paysite/` link
- player category tags, named from their canonical URL slugs so localized
  pages still produce English tag names
- relative publish date (`N days ago` / `N days geleden`) converted to ISO
- linked performers when the page has `/pornstar/` links
- title, thumbnail and duration from search cards; title searches hydrate the
  leading cards from their video pages so `sceneByName` and fragment lookups
  also include tags, studio, date and performers
- performer name, profile URL and image from `/pornstar/<slug>`

## URLs

- Scenes: `https://www.tubeon.com/<lang>/video/<id>/<slug>`
- Search: `https://www.tubeon.com/nl/search/videos/<query>`
- Performers: `https://www.tubeon.com/nl/pornstar/<slug>`
- Pornstar index: `https://www.tubeon.com/nl/pornstars`

## Stash actions

- `sceneByURL`, `sceneByName`, `sceneByFragment` and
  `sceneByQueryFragment`.
- `performerByURL`, `performerByName` and `performerByFragment`.

## CLI

```bash
python3 tubeon_scraper.py scene 'https://www.tubeon.com/nl/video/<id>/<slug>'
python3 tubeon_scraper.py search "Tattooed brunette fulfills her lesbian urges"
python3 tubeon_scraper.py batch urls.txt --out scenes.jsonl
```

Stash mode:

```bash
echo '{"url":"https://www.tubeon.com/nl/video/<id>/<slug>"}' \
  | python3 tubeon_scraper.py --stash sceneByURL
```

## Proxy

`TUBEON_PROXY`, then the standard `HTTPS_PROXY` / `HTTP_PROXY` /
`ALL_PROXY` variables, upper or lower case.

## Tests

```bash
python3 -m pytest scrapers/tubeon/tests -q
```

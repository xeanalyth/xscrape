# Pornbox scraper

Stash metadata scraper for **Pornbox** (`pornbox.com`), a GTFlix storefront for
studio scenes. The site is a JavaScript shell, so the scraper uses the same
public JSON endpoints the pages call:

- `/contents/<id>` for scene metadata
- `/store/search?q=<query>&skip=0` for scene and model search
- `/model/info/<id>` for performer profiles
- `/store/trending` for `--index` listing discovery

## Community check

Adopted from the installed community `Pornbox` YAML scraper as a rewrite into
the xscrape script-scraper conventions. The community scraper declared
`sceneByQueryFragment` with `queryURL: "{url}"`; Stash sends a title-only query
fragment without a `url` key, so the literal `%7Burl%7D` was requested and the
scrape failed with `unsupported protocol scheme ""`. It only exposed scene
fields through a JSON parser and had no performer actions.

This package declares explicit `--stash <camelCaseOperation>` operations, both
fragment actions with a title/code search fallback, performer actions and a
`{}` miss result. Disable the community copy before deploying; the community
directory is moved outside the Stash scrapers tree by
`python3 builder/community_check.py --package pornbox --disable`.

## Files

| File | Purpose |
| --- | --- |
| `pornbox.yml` | Stash script scraper definition. |
| `pornbox_scraper.py` | JSON API parser and `--stash` CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, action and index tests with recorded fixtures. |

## Supported actions

- `sceneByURL` — `pornbox.com/application/watch-page/<id>`
- `sceneByName` — scene search, up to five results
- `sceneByFragment` — scene edit **Scrape** button
- `sceneByQueryFragment` — scene query dialog and `scrapeSingleScene`
- `performerByURL` — `pornbox.com/application/model/<id>`
- `performerByName` — model search
- `performerByFragment` — model URL or name lookup

## Scene fields

- Title, trailing production code (`GP3561`, `SZ39`), release date converted to
  the site's CET calendar date and full runtime (as seconds)
- Description, studio, poster image and canonical watch-page URL
- Cast from the scene's female and male model lists, with model profile URLs
  and gender
- Tags from the scene's niche list, normalised through
  `xscrape_common.tags`

## Performer fields

Name, canonical model URL, gender, country, aliases from the stage-name list,
profile image and normalised model niche tags.

## Media and yt-dlp

Full scenes are paid (PPV or membership); public pages expose only the
metadata and preview trailers, so this is a metadata-only package and ships no
yt-dlp extractor. The live target sets `skip_ytdlp = true`. yt-dlp's bundled
`PornboxIE` can read metadata and formats when the session has access, but a
real scene target returns no formats without an account.

## Index discovery

`pornbox_scraper.py --index` reads the latest scene links from the manifest
`index_url` (`https://pornbox.com/store/trending`).

## Proxy

The scraper honours `PORNBOX_PROXY`, then the standard `HTTPS_PROXY`,
`HTTP_PROXY` and `ALL_PROXY` variables (upper or lower case). Use `--proxy`
for a one-off override. Local Stash and downloader hosts should stay in
`NO_PROXY`.

## CLI

```bash
python3 pornbox_scraper.py scene 'https://pornbox.com/application/watch-page/<id>'
python3 pornbox_scraper.py search 'Scene title GP3561'
python3 pornbox_scraper.py performer 'https://pornbox.com/application/model/<id>'
python3 pornbox_scraper.py performers 'Performer Name'
python3 pornbox_scraper.py batch urls.txt --out scenes.jsonl
```

Stash uses the explicit form:

```bash
python3 pornbox_scraper.py --stash sceneByURL
```

with the JSON fragment on stdin.

## Tests

```bash
python3 -m pytest -q scrapers/pornbox/tests
```

The tests load saved JSON fixtures and make no network requests.

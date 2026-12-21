# Gay.Bingo scraper

Stash metadata scraper and yt-dlp extractor for **gay.bingo**, an itube
catalogue of gay scenes.

## Files

| File | Purpose |
| --- | --- |
| `gaybingo.yml` | Stash script scraper definition. |
| `gaybingo_scraper.py` | Scene/performer parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/gaybingo.py` | yt-dlp plugin for the HLS player. |
| `tests/` | Offline parser, package and extractor tests. |

## Stash actions

- `sceneByURL` for `/video/<id>` and `/embed/<id>`.
- `sceneByName` uses `/search/<query>`.
- `sceneByQueryFragment` reads the selected URL or looks the title up.
- `sceneByFragment` fetches the URL or cleans the filename, searches, then
  fetches the best match.
- `performerByURL` for `/model/<name>`.
- `performerByName` uses `/models/search/<query>`.
- `performerByFragment` uses the selected URL or name lookup.

Scene pages supply the title, code, canonical URL, date, duration, artwork and
tags from the schema.org microdata and the hidden `videoInfo` JSON object.
Linked models become performers; tags and categories become tags. Older scenes
do not carry model links, so their performer list is omitted. Scene pages do
not expose a channel or a meaningful description.

Model profiles supply the name, biography, country of birth, gender, ethnicity,
hair/eye colour, height, weight, tattoo/piercing flags and foreskin status.
The profile page has no photo; the model's listing card image is looked up
through `/models/search/<name>` when available.

## yt-dlp

Scene and embed pages carry a signed HLS master playlist in the HTML5 player.
The plugin reads the `videoInfo` JSON and `<source>` URL for the title,
duration, upload date, thumbnail and stream.

```sh
yt-dlp 'https://gay.bingo/video/<id>'
```

## Proxy

`GAYBINGO_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case), with `NO_PROXY` honoured. `curl` handles HTTP(S) proxies. Pass
`--proxy` to override for one run.

## CLI

```bash
python3 gaybingo_scraper.py scene 'https://gay.bingo/video/<id>'
python3 gaybingo_scraper.py search 'Scene title'
python3 gaybingo_scraper.py model 'https://gay.bingo/model/<name>'
python3 gaybingo_scraper.py models 'Model Name'
python3 gaybingo_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python -m pytest scrapers/gaybingo/tests -q
```

## Limitations

Scene pages do not expose a studio/channel field, and older scenes omit the
linked model list. Model profile pages use a generic placeholder instead of a
profile photo; the scraper falls back to the listing card image.

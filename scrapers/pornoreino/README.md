# PornoReino (KVS)

Stash script scraper for **pornoreino.com** (English, Spanish and Portuguese
language hosts), plus a yt-dlp extractor and a standalone Python CLI.

PornoReino is a KVS site. Scene pages live at
`https://en.pornoreino.com/videos/<slug>` (and `/embed/<id>`), performer pages
at `https://en.pornoreino.com/pornstar/<slug>`, and search at
`https://en.pornoreino.com/search-porn/<query>`. Scene pages expose the player
configuration as KVS `flashvars`; the title, description, artwork, duration,
date, cast and studio also appear in the page HTML and JSON-LD. The parser,
HTTP and proxy handling and the Stash fragment wiring live in the shared
[`_xscrape_kvs`](../_xscrape_kvs) runtime; this package owns the site YAML,
manifest and entry point.

## Actions

`sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`,
`performerByURL`, `performerByName` and `performerByFragment`.

Scene pages supply the title, description, poster, duration, upload date,
linked studio, performers, categories and tags. Performer pages supply the
name, image, biography, country, height and weight from the model info list.
The yt-dlp extractor reads the SD/HD MP4 URLs from the KVS `flashvars` block.

## Files

| File | Purpose |
| --- | --- |
| `pornoreino.yml` | Stash script scraper. |
| `pornoreino_scraper.py` | Thin entry point into the shared KVS runtime. |
| `manifest` | Stash package manifest. |
| `tests/` | Package wiring tests. |

## Install

Copy `pornoreino.yml` and `pornoreino_scraper.py` next to an installed
`_xscrape_kvs` directory (or install the package from the xscrape index), then
reload scrapers in **Settings → Metadata Providers**.

## Settings

Requests honour `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), with `NO_PROXY` honoured. Pass `--proxy` to override for one
run. SOCKS proxies are handled through `curl`.

## Tests

```sh
python -m pytest scrapers/pornoreino/tests -q
python -m pytest scrapers/_xscrape_kvs/tests/test_pornoreino.py -q
```

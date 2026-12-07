# 12MILF package

Stash metadata scraper and yt-dlp extractor for `https://www.12milf.com/`.

## Contents

| Path | Purpose |
| --- | --- |
| `12milf.yml` | Stash scraper definition (scene + performer actions). |
| `12milf_scraper.py` | Stash script scraper and standalone CLI. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/12milf.py` | yt-dlp extractor. |
| `tests/` | Offline fixture tests for both scrapers. |

## Site behaviour

12milf is WordPress with the KingTube theme and Clean Tube Player. Scene
pages are regular posts: `https://www.12milf.com/<slug>/` (optionally with a
language prefix such as `/fr/`). Each page includes:

* schema.org `VideoObject` microdata and JSON-LD (title, description,
  upload date, poster, duration);
* a Clean Tube Player iframe:
  `.../clean-tube-player/public/player-x.php?q=<base64>`; the decoded payload
  is a query string whose `tag` value is URL-encoded HTML with 240p, 360p,
  480p and 720p `<source>` elements;
* `/c/<slug>/` category links, `/tag/<slug>/` tag links and
  `/actor/<slug>/` performer links;
* a WordPress actors taxonomy at `/wp-json/wp/v2/actors`.

The first request can return a 1.2 KB "Pagina laden" timezone gate that sets
`tm_ads_visitor_timezone` and reloads. The scrapers therefore normalise the
host to `www.12milf.com`, send
`tm_ads_visitor_timezone=Europe/Berlin` on every request and retry a gate
through curl_cffi. Non-www URLs are normalised before fetching.

## Stash

Copy `12milf.yml` and `12milf_scraper.py` into the same Stash `scrapers`
directory. The YAML implements:

* `sceneByURL`, `sceneByName`, `sceneByQueryFragment`, `sceneByFragment`
* `performerByURL`, `performerByName`, `performerByFragment`

Script protocol: `python3 12milf_scraper.py --stash <action>` reads a JSON
fragment from stdin and writes JSON to stdout. `sceneByName` and
`performerByName` return arrays; the other actions return one fragment.

Extracted scene fields: title, details, date, image, URL, studio (`12MILF`),
performers, tags (categories + tags) and duration. Performer fields: name,
URL and, when the actors taxonomy provides one, details/image.

## yt-dlp

Put `12milf/` on `PYTHONPATH` (or copy `yt_dlp_plugins/` next to your yt-dlp
plugins) and run:

```sh
PYTHONPATH=/path/to/12milf yt-dlp --simulate --dump-json \
  'https://www.12milf.com/helena-prices-steamy-solo-show/'
```

The extractor supports www/non-www and language-prefixed scene URLs. It sets
the timezone cookie, retries the gate, decodes all four MP4 sources, and
reports title, description, thumbnail, duration, upload date, cast,
categories, tags and studio.

## Standalone CLI

```sh
python3 12milf_scraper.py scene 'https://www.12milf.com/<slug>/'
python3 12milf_scraper.py formats 'https://www.12milf.com/<slug>/'
python3 12milf_scraper.py search 'scene title'
python3 12milf_scraper.py performer 'https://www.12milf.com/actor/<slug>/'
python3 12milf_scraper.py performers 'Performer Name'
python3 12milf_scraper.py batch urls.txt --out scenes.jsonl
```

Proxy configuration: `--proxy`, `TWELVEMILF_PROXY`, `HTTPS_PROXY`,
`HTTP_PROXY` or `ALL_PROXY`. `socks5://` is normalised to `socks5h://` and
handled by curl; `curl_cffi` is used for browser/TLS challenges.

## Tests

```sh
python3 -m pytest 12milf/tests -q
```

The tests use saved HTML/JSON fixtures and make no network requests.

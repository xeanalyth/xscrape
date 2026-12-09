# Hot Guys Fuck package

Stash metadata scraper for `https://www.hotguysfuck.com/`.

## Contents

| Path | Purpose |
| --- | --- |
| `hotguysfuck.yml` | Stash script-scraper definition (scene actions). |
| `hotguysfuck_scraper.py` | Stash script scraper and standalone CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser/API tests. |

## Why this local scraper exists

The previous `HotGuysFuck.yml` sent `api.hotguysfuck.com` requests without the
required `SITE: 2` header and parsed search dates as `Jan 02 2006`. Search
results return only a month/day (`Dec 04`) or an empty string, so Stash logged
warnings such as:

```text
Error parsing date string '' using format 'Jan 02 2006'
Error parsing date string 'Aug 14' using format 'Jan 02 2006'
```

This package calls the same API with `SITE: 2`. Search results omit the
year-less date entirely; after a result is chosen the script fetches the full
video record, which contains an ISO date (`2026-12-04`), description, tags and
performers.

## Stash actions

* `sceneByURL` – `/video/<slug>` URLs.
* `sceneByName` – search results for the query dialog.
* `sceneByQueryFragment` – refetch the selected search result.
* `sceneByFragment` – strip downloader noise from a filename, search, then
  fetch the full scene.
* `performerByURL` – `/model/<slug>` pages (name, image, bio, gender, height,
  weight, country).
* `performerByName` – model search API for the performer query dialog.
* `performerByFragment` – resolve a selected performer URL or name, then fetch
  the full model record.

Install `hotguysfuck.yml` and `hotguysfuck_scraper.py` in the same Stash
scrapers directory, or make the script path absolute in the YAML.

## yt-dlp extractor

`yt_dlp_plugins/extractor/hotguysfuck.py` adds a local yt-dlp extractor for
`https://www.hotguysfuck.com/video/<slug>` scene pages. It calls the public
`api.hotguysfuck.com/api/video` endpoint with the network `SITE: 2` header and
returns the title, id, description, duration, release date, thumbnail, cast,
tags and the trailer HLS stream (plus any member streams present).

```sh
yt-dlp 'https://www.hotguysfuck.com/video/<slug>'
```

The extractor is scene-focused; model pages stay with the Stash scraper.
Offline tests live in `tests/test_hotguysfuck_yt_dlp.py`.

## Proxy

The script uses `HOTGUYSFUCK_PROXY` first, then `HTTPS_PROXY`, `HTTP_PROXY`
and `ALL_PROXY` (upper or lower case). Stash exports its proxy environment to
scraper scripts, so no proxy URL is hard-coded. SOCKS proxies are normalised
to `socks5h://`/`socks4a://` and handled by `curl`.

## CLI

```sh
python3 hotguysfuck_scraper.py scene \
  'https://www.hotguysfuck.com/video/<slug>'
python3 hotguysfuck_scraper.py search 'scene title'
```

## Tests

The tests are offline and use inline JSON fixtures.

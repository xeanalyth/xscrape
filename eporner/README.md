# Eporner.com scraper

Stash metadata scraper and standalone CLI for **eporner.com**, using the public
Eporner API v2.

## Why this local scraper exists

The previous `Eporner.yml` built scene searches as:

```text
https://www.eporner.com/search/<query>/
```

That URL now redirects to `/tag/<query>/` and then to Eporner's age-verification
page, so plain HTTP clients receive a 404/no-result response. This package uses:

- `https://www.eporner.com/api/v2/video/search/` for title search
- `https://www.eporner.com/api/v2/video/id/` for scene lookup

The API returns title, URL, upload date, duration, thumbnail and keywords
without the age gate.

## Files

| File | Purpose |
| --- | --- |
| `eporner.yml` | Stash script-scraper definition. |
| `eporner_scraper.py` | Stash script scraper, standalone CLI and batch tool. |
| `yt_dlp_plugins/extractor/eporner.py` | yt-dlp plugin (`EpornerIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline tests and recorded API fixtures. |

## Stash actions

- `sceneByURL` — `/video-<id>/`, `/embed/<id>/` and `/porno-video/` URLs.
- `sceneByName` — API title search for the query dialog.
- `sceneByQueryFragment` — refetch the chosen URL, or search by title.
- `sceneByFragment` — use an embedded video id when present, otherwise search by
  the cleaned filename.
- `performerByURL` — `/pornstar/<slug>/` profiles (bio, country, ethnicity,
  eye/hair colour, height, weight, measurements).
- `performerByName` — performer links from the site search page.
- `performerByFragment` — selected performer URL or name lookup.

Search results come from the API. When a full scene is fetched, the watch page
is also read through the configured proxy for its description, channel/studio,
performer links (when present) and richer category/tag names. If the page is
age-gated or unavailable, the scraper falls back to the API fields.

## CLI

```sh
python3 eporner_scraper.py scene 'https://www.eporner.com/video-hpv3subbya1/gizelle-blanco-and-jane-rogers-compete-in-a-steamy-showdown-with-cute-haley-spades/'
python3 eporner_scraper.py scene hpv3subbya1
python3 eporner_scraper.py search 'Jane Rogers'
python3 eporner_scraper.py batch urls.txt --out scenes.jsonl
```

## yt-dlp

The plugin (`EpornerIE`, adapted from the official extractor in yt-dlp
2026.12.06) accepts `/video-<id>/<slug>/`,
`/hd-porn/<id>/<slug>/` and `/embed/<id>` URLs. It reads the page hash, derives
the player API token and exposes every MP4 quality plus the HLS manifest when
available.

```sh
yt-dlp 'https://www.eporner.com/video-cWnyX0nJr06/fun-with-dildo-in-locker-room/'
```

## Proxy / geoblocking

Eporner is used through the configured Stash proxy from Australia. The scraper
honours, in order:

1. `--proxy`
2. `EPORNER_PROXY`
3. `HTTPS_PROXY` / `https_proxy`
4. `HTTP_PROXY` / `http_proxy`
5. `ALL_PROXY` / `all_proxy`

`NO_PROXY`/`no_proxy` is honoured for environment proxies. SOCKS URLs are
normalised to `socks5h://`/`socks4a://` so DNS is resolved by the proxy.

## Tests

```sh
python3 -m pytest -q
```

The tests use recorded API responses and never touch the network.

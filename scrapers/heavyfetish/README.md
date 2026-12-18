# HeavyFetish package

Stash script scraper and yt-dlp extractor for `heavyfetish.com`.

## Files

- `heavyfetish.yml` / `heavyfetish_scraper.py` — Stash script scraper.
- `manifest` — Stash package metadata. `version` is a compact UTC timestamp
  (`YYYYMMDD.HHMMSS`) matching `date`; `content_hash` is the SHA-256 of the
  files listed in the manifest.
- `yt_dlp_plugins/extractor/heavyfetish.py` — yt-dlp extractor plugin
  (`HeavyFetishIE`).
- `tests/` — offline unit tests and page fixtures.

## Stash

Copy `heavyfetish.yml` and `heavyfetish_scraper.py` into the Stash scrapers
directory (or install the package from the xscrape index), then reload
scrapers. The script supports:

- Scenes: `sceneByURL` (`/videos/<id>/<slug>/`, `/videos/<slug>/`,
  `/embed/<id>/`), `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`
- Performers: `performerByURL` (`/fetish-models/<slug>/`), `performerByName`,
  `performerByFragment`

Extracted scene fields: title, canonical URL, release date, duration, poster,
studio (`HeavyFetish`), linked models, and categories + tags. Scene pages do
not carry a per-scene description — the meta description is generic
category copy, so `details` is omitted. Performer fields: name, canonical
model URL, linked official site when present, image and biography when the
page has one.

Images are fetched with `curl_cffi` TLS impersonation and returned as `data:`
URIs because the site's image host answers plain requests with the
BunnyShield challenge. Fallback listing images keep their original URLs.

Title search uses `/search/?q=<query>`; search cards supply the title, URL,
image and duration. `sceneByFragment` resolves a filename title through that
search and then fetches the matching watch page. `performerByName` tries the
direct `/fetish-models/<slug>/` page first and falls back to the cast shown on
matching scene pages.

## yt-dlp

Install the extractor with the repository installer:

```sh
./install.sh --no-stash
```

The extractor reads the KVS `flashvars` object and exposes every progressive
MP4 rendition (`480p`, `720p`, `1080p` when present). It sets title, canonical
URL, upload date, duration, thumbnail, model/uploader, categories, tags and
age limit.

For a run with a site-specific proxy:

```sh
HEAVYFETISH_PROXY='socks5h://user:pass@host:1080' \
  yt-dlp --skip-download --print '%(title)s' \
  'https://heavyfetish.com/videos/<id>/<slug>/'
```

## Proxy and BunnyShield

Proxy order: `--proxy`, `HEAVYFETISH_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `socks5://` is normalised to `socks5h://`
and `socks4://` to `socks4a://`. `NO_PROXY` is honoured for environment
proxies. `HEAVYFETISH_IMPERSONATE` overrides the curl_cffi browser profile
(default `chrome`) and `HEAVYFETISH_COOKIES` supplies an optional Cookie
header for the scraper.

A plain request to the site or its image host is answered with a 403
BunnyShield proof-of-work page (`Establishing a secure connection ...`,
`data-pow`, `shield-challenge.js`). With `curl_cffi` Chrome impersonation and
the configured proxy the pages return HTTP 200. The package does not ship a
challenge solver; if curl_cffi is unavailable and the page is challenged, it
raises an explicit error explaining how to configure `curl_cffi` and the
proxy.

## Tests

```sh
python3 -m pytest heavyfetish/tests -q
```

Fixtures are page snippets and tests never touch the network.

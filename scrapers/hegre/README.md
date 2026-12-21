# Hegre scraper

Stash scene, gallery and performer metadata for **hegre.com**, plus a standalone
Python CLI/script scraper.

## Files

| File | Purpose |
| --- | --- |
| `hegre.yml` | Stash script scraper definition. |
| `hegre_scraper.py` | Scene, gallery, performer, search and CLI logic. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, embedding and wiring tests. |

## Stash actions

- `sceneByURL` — `/movies/`, `/films/`, `/massage/` and `/sexed/` pages.
- `sceneByName` — film search at `/?types=Film&q=<query>&locale=en`.
- `sceneByFragment` / `sceneByQueryFragment` — selected scene URL, or a
  title/filename search that re-reads the best match's scene page.
- `galleryByURL` — `/photos/<slug>` and `/galleries/<slug>` pages.
- `galleryByFragment` — selected gallery URL, or a gallery title search.
- `performerByURL` — `/models/<slug>` profiles (name, image, country,
  birthdate, height, weight, biography and tags).
- `performerByName` — model search at `/?q=<query>&types=Model&locale=en`.
- `performerByFragment` — selected performer URL, or a name search.

Every page request forces `?locale=en` because Hegre localises page text from
the requester's IP rather than a cookie. Final scene and performer results
embed their 640px thumbnail as a `data:` URI, fetched through the same
browser-impersonating session as the page. Search results carry no embedded
image, and `sceneByName` is wrapped with `search_images_scraper.py`.

## Media

Full films are members-only. This package supplies metadata only and ships no
yt-dlp extractor.

## Proxy

Proxy order: `--proxy`, `HEGRE_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/
`ALL_PROXY` (upper or lower case). `curl_cffi` provides Chrome TLS
impersonation; `curl` handles HTTP(S) and SOCKS proxies as a fallback.

## Tests

```sh
python3 -m pytest scrapers/hegre/tests -q
```

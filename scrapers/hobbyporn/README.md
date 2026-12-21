# HobbyPorn scraper

Stash scene and performer metadata for **hobby.porn**, plus a standalone Python
CLI/script scraper.

## Files

| File | Purpose |
| --- | --- |
| `hobbyporn.yml` | Stash script scraper definition. |
| `hobbyporn_scraper.py` | Scene, performer, search and CLI logic. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, embedding and wiring tests. |

## Stash actions

- `sceneByURL` — `/video/<slug>/` pages.
- `sceneByName` — `/search/<query>/` result cards.
- `sceneByFragment` / `sceneByQueryFragment` — selected scene URL, or a
  title/filename search that re-reads the best match's video page.
- `performerByURL` — `/model/<slug>/` profiles (name, image, biography,
  country, ethnicity, height, weight and hair colour when present).
- `performerByName` — model lookup from the alphabetised `/models/<letter>/`
  listing (the site has no dedicated model search endpoint).
- `performerByFragment` — selected performer URL, or a name lookup.

Final scene and performer results embed their thumbnail as a `data:` URI,
fetched through the same browser-impersonating session as the page. Search
results carry no embedded image, and `sceneByName` is wrapped with
`search_images_scraper.py`.

## Media and limitations

Videos play through partner players and the site exposes no download source,
so this package supplies metadata only and ships no yt-dlp extractor. There
are no gallery or group actions; the model photo tab has no album pages to
scrape.

## Proxy

Proxy order: `--proxy`, `HOBBYPORN_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/
`ALL_PROXY` (upper or lower case). `curl_cffi` provides Chrome TLS
impersonation; `curl` handles HTTP(S) and SOCKS proxies as a fallback.

## Tests

```sh
python3 -m pytest scrapers/hobbyporn/tests -q
```

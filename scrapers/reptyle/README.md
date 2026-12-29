# Reptyle network scraper

Stash metadata scraper, yt-dlp extractor and standalone CLI for the
**Reptyle / Gamma** network: `familystrokes.com`, `mylf.com`, `freeuse.com`,
`swappz.com`, `badmilfs.com`, `dadcrush.com` and the other public tour sites in
the network. The members-only `app.reptyle.com` area is not scraped because it
requires an authenticated session. `teamskeet.com` has its own metadata-only
`teamskeet` package. The merged package replaces the earlier separate
FamilyStrokes package and covers the rest of the Reptyle domain list.

## Files

| File | Purpose |
| --- | --- |
| `reptyle.yml` | Stash script scraper definition. |
| `reptyle_scraper.py` | Scene, performer and series parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/reptyle.py` | yt-dlp extractor (`ReptyleIE`) for the free public trailer. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/movies/<slug>` or `/movies/<numeric-id>` on the supported
  Reptyle network domains (not `teamskeet.com`).
- `sceneByName` — `/search?filter=<query>` video cards.
- `sceneByQueryFragment`, `sceneByFragment`.
- `performerByURL` — `/models/<slug>` profile pages where the site publishes
  them (for example `teamskeet.com` and `swappz.com`).
- `performerByName`, `performerByFragment`.
- `groupByURL` — `/series/<slug>` collection pages.

Scene fields include title, code, date, image, details, studio (the series
brand with its `/series/<slug>` URL), performers and tags. Final scene,
performer and group results embed artwork as a data URI; search actions stay
lightweight.

## yt-dlp

The full scene is members-only. The plugin resolves the embedded Cloudflare
Stream id through the network's public stream endpoint and returns the HLS
qualities for the free trailer, each labelled `Free public trailer`.

```sh
yt-dlp 'https://www.mylf.com/movies/<slug>'
```

## Proxy

`REPTYLE_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs
are normalised to `socks5h://` / `socks4a://`. Outside the sites' allowed
regions they redirect to a `/verify` funnel, so a proxy is required from those
networks; the scraper reports the redirect clearly instead of scraping the
verification page.

## Tests

```sh
python3 -m pytest -q
```

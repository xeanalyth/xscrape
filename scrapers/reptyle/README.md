# Reptyle network scraper

Stash metadata scraper, yt-dlp extractor and standalone CLI for the
**Reptyle / TeamSkeet / Gamma** network: `teamskeet.com`, `familystrokes.com`,
`mylf.com`, `freeuse.com`, `swappz.com`, `badmilfs.com`, `dadcrush.com` and the
other public tour sites in the network. The members-only `app.reptyle.com`
area is not scraped because it requires an authenticated session. The merged
package replaces the earlier separate TeamSkeet and FamilyStrokes packages and
covers the full Reptyle domain list.

## Files

| File | Purpose |
| --- | --- |
| `reptyle.yml` | Stash script scraper definition. |
| `reptyle_scraper.py` | Scene, performer and series parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/reptyle.py` | yt-dlp extractor (`ReptyleIE`) for the free public trailer. |
| `tests/` | Offline parser, catalog and manifest tests. |

## Stash actions

- `sceneByURL` — `/movies/<slug>` or `/movies/<numeric-id>` on any supported
  Reptyle network domain.
- `sceneByName` — `/search?filter=<query>` video cards.
- `sceneByQueryFragment`, `sceneByFragment`.
- `performerByURL` — `/models/<slug>` profile pages where the site publishes
  them (for example `teamskeet.com`, `mylf.com` and `swappz.com`).
- `performerByName`, `performerByFragment`.
- `groupByURL` — `/series/<slug>` collection pages.

Scene fields include title, code, date, image, details, studio (the series
brand with its `/series/<slug>` URL), performers and tags. TeamSkeet scenes map
to their canonical substudio name from the `/series` catalog, while the other
sites use their host brand. Final scene, performer and group results embed
artwork as a data URI; search actions stay lightweight.

## Substudios and umbrella catalog

The TeamSkeet substudio list from `https://www.teamskeet.com/series` is stored
in `TEAMSKEET_SERIES` so series names and studio attribution stay consistent
even when the series page changes. The six studio sites listed on the
TeamSkeet `/series/premium` page are recorded in `UMBRELLA_STUDIOS` /
`UMBRELLA_SITES`; their domains and display names cover TeamSkeet,
FamilyStrokes, MYLF, Swappz, FreeUse and Pervz.

The standalone CLI exposes the live catalogs with `series` and `studios`. The
manifest `trigger_words` list covers the network brands, the six umbrella
studios and every series published across the supported site catalogs in joined
and spaced forms.

## yt-dlp

The full scene is members-only. The plugin resolves the embedded Cloudflare
Stream id through the network's public stream endpoint and returns the HLS
qualities for the free trailer, each labelled `Free public trailer`.

```sh
yt-dlp 'https://www.teamskeet.com/movies/<slug>'
```

## Proxy

`REPTYLE_PROXY` or `TEAMSKEET_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or
`ALL_PROXY`. SOCKS URLs are normalised to `socks5h://` / `socks4a://`. Outside
the sites' allowed regions they redirect to a `/verify` funnel, so a proxy is
required from those networks; the scraper reports the redirect clearly instead
of scraping the verification page.

## CLI

```sh
python3 reptyle_scraper.py scene 'https://www.teamskeet.com/movies/<slug>'
python3 reptyle_scraper.py search '<title>'
python3 reptyle_scraper.py performer 'https://www.teamskeet.com/models/<slug>'
python3 reptyle_scraper.py performers '<name>'
python3 reptyle_scraper.py group 'https://www.teamskeet.com/series/<slug>'
python3 reptyle_scraper.py series
python3 reptyle_scraper.py studios
```

`--index` lists scene links from the manifest index URL.

## Tests

```sh
python3 -m pytest scrapers/reptyle/tests -q
```

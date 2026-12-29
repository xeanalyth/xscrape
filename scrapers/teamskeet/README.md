# TeamSkeet scraper

Metadata-only Stash scraper and standalone CLI for **TeamSkeet**
(`teamskeet.com`), a studio network tour site. The package treats TeamSkeet
as a studio for metadata: it maps scenes to their TeamSkeet substudio/series
and records the six studio sites under the wider TeamSkeet/Reptyle umbrella.
Full scenes are members-only, so no yt-dlp extractor is shipped.

## Community check

No covering community scraper was found for `teamskeet.com`.

## Files

| File | Purpose |
| --- | --- |
| `teamskeet.yml` | Stash script scraper definition. |
| `teamskeet_scraper.py` | Scene, performer, series and substudio parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser tests plus recorded fixtures. |

## Stash actions

- `sceneByURL` — `/movies/<slug>`.
- `sceneByName` — `/search?filter=<query>` video cards.
- `sceneByFragment`, `sceneByQueryFragment`.
- `performerByURL` — `/models/<slug>` profile pages, including biography, hair,
  ethnicity, nationality mapped to a country code, measurements, height,
  weight and birthdate when present.
- `performerByName` — direct model slug lookup with a sitemap fallback.
- `performerByFragment`.
- `groupByURL` — `/series/<slug>` collection pages as Stash groups.

Scene fields include title, code, canonical URL, date, poster, description,
studio (the substudio/series brand with its `/series/<slug>` URL), performers
and tags. Series pages map to Stash groups with their synopsis and artwork;
groups are attributed to the TeamSkeet studio. Final scene, performer and
group results embed artwork as a data URI; search actions stay lightweight.

## Substudios and umbrella sites

The substudio catalog is taken from `https://www.teamskeet.com/series` (the
series cards shown on the site) and stored in `TEAMSKEET_SERIES` so scene
studio names and trigger words stay consistent even when the series page
changes. The six studio sites listed on the TeamSkeet premium/series page are
TeamSkeet, FamilyStrokes, MYLF, Swappz, FreeUse and Pervz; their domains and
display names live in `UMBRELLA_STUDIOS` / `UMBRELLA_SITES`. The standalone
CLI exposes the live lists with `series` and `studios`.

The separate `reptyle` package covers the other Reptyle network domains;
`teamskeet.com` is handled by this package so only one scraper answers for
the site.

## Proxy

`TEAMSKEET_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs
are normalised to `socks5h://` / `socks4a://`. Outside the site's allowed
regions TeamSkeet redirects to its `/verify` funnel, so a proxy is required
from those networks; the scraper reports the redirect clearly instead of
scraping the verification page.

## CLI

```sh
python3 teamskeet_scraper.py scene 'https://www.teamskeet.com/movies/<slug>'
python3 teamskeet_scraper.py search '<title>'
python3 teamskeet_scraper.py performer 'https://www.teamskeet.com/models/<slug>'
python3 teamskeet_scraper.py performers '<name>'
python3 teamskeet_scraper.py group 'https://www.teamskeet.com/series/<slug>'
python3 teamskeet_scraper.py series
python3 teamskeet_scraper.py studios
```

`--index` lists scene links from the manifest index URL.

## Tests

```sh
python3 -m pytest scrapers/teamskeet/tests -q
```

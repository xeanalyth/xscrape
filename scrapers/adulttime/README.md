# Adult Time network scraper

Stash metadata scraper for the **Adult Time** network
(`adulttime.com`, `puretaboo.com`, `girlsway.com`, `devilsfilm.com`,
`joymii.com`, `21naturals.com` and the rest of the family). The network's
freetour sites share the same Gamma/Algolia catalogue; this package uses that
public search API and needs no browser.

Female Submission, Evil Angel, GenderXFilms, Taboo Heat, 21Sextury and Burning
Angel are all part of this package.

## Brand coverage

The manifest declares scene, gallery, group and performer URL patterns for the
network's public Gamma brand tour sites, including the newer Addicted2Girls,
AllBlackX, Biphoria, Blowpass, Chaos Men, DFXtra, Diabolic, Disruptive Films,
Filthy Kings, Gangbang Creampie, Girlfriends Films, HardX, InterracialVision,
LesbianX, Lethal Hardcore, Lethal Hardcore VR, Mommy Blows Best, Only Teen
Blowjobs, Pride Studios, Throated, Wicked and Zero Tolerance Films sites.
It also covers the full Evil Angel network (including its sub-brand domains),
GenderXFilms, Taboo Heat, Female Submission, 21Sextury and Burning Angel,
using each brand site's own Algolia credentials where its catalogue differs
from Adult Time's main index. Evil Angel studio overrides, parent studio
mapping, GenderXFilms partner channels and the 21Sextury network parent are
preserved.

Name and fragment searches query all merged catalogues, then rank the combined
results by title/name match. Channels without a separate Gamma tour site —
internal Adult Time channels and non-Gamma partner channels such as Vixen,
Tushy, Blacked and Deeper — are scraped through their `adulttime.com` URLs, and
search results for them fall back to canonical `adulttime.com` links instead of
guessing a `.com` host.

## Files

| File | Purpose |
| --- | --- |
| `adulttime.yml` | Stash script scraper definition. |
| `adulttime_scraper.py` | Algolia client, parsers, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/femalesubmission.py` | yt-dlp extractor for Female Submission free public trailers. |
| `yt_dlp_plugins/extractor/21sextury.py` | yt-dlp extractor for 21Sextury free public trailers. |
| `yt_dlp_plugins/extractor/burningangel.py` | yt-dlp extractor for Burning Angel free public trailers. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/en/video/<sitename>/<slug>/<id>` on any supported network
  site.
- `sceneByName`, `sceneByQueryFragment`, `sceneByFragment`.
- `galleryByURL` — `/en/photo/<slug>/<set-id>` or a video URL whose scene has
  an attached photoset.
- `galleryByFragment`.
- `groupByURL` — `/en/dvd/<slug>/<movie-id>` or `/en/movie/<slug>/<id>`.
- `performerByURL` — `/en/pornstar/view/<name>/<actor-id>`.
- `performerByName`, `performerByFragment`.

Scene results include title, code, release date, duration, image, details,
studio (with the network parent where StashDB models one), performers with
profile URLs, and categories/content tags. Galleries and groups map the
photoset/movie records to Stash galleries and groups.

## yt-dlp

Female Submission, 21Sextury and Burning Angel full scenes are members-only.
The packaged `FemaleSubmissionIE`, `Sextury21IE` and `BurningAngelIE` plugins
return the free public trailer qualities and label each format
`Free public trailer`.

```sh
yt-dlp 'https://www.femalesubmission.com/en/video/<site>/<slug>/<id>'
yt-dlp 'https://www.21sextury.com/en/video/<site>/<slug>/<id>'
yt-dlp 'https://www.burningangel.com/en/video/<site>/<slug>/<id>'
```

## Proxy

`ADULTTIME_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or
lower case). SOCKS URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

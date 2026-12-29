# Youngtek scraper

Stash scene and performer metadata, yt-dlp extractors and a standalone Python
CLI/script scraper for the **Youngtek** tube aggregator: **EMPFlix**
(`empflix.com`) and **TNAFlix** (`tnaflix.com`).

Both sites share the same scene template and profile markup. Scene pages
publish schema.org `VideoObject` JSON-LD, a `video-detail-badges` category
block, a hidden `#video-data` tag list and a plain `<video><source>` player
with signed MP4 qualities. EMPFlix accepts an optional locale prefix
(`/fr/.../video<id>`), the short `/video/<id>` form and legacy
`/videos/<slug>-<id>.html` links; TNAFlix marks tagged cast with `badge-kiss`
profile badges. Performer profiles live at `/profile/<slug>` (with optional
locale prefix).

This package replaces the separate `empflix` and `tnaflix` packages.

## Files

| File | Purpose |
| --- | --- |
| `youngtek.yml` | Stash script scraper covering both sites. |
| `youngtek_scraper.py` | Host-routing CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/empflix.py` | yt-dlp plugin (`EMPFlixIE`). |
| `yt_dlp_plugins/extractor/tnaflix.py` | yt-dlp plugin (`TNAFlixIE`). |
| `manifest` | Stash package manifest (`category: aggregator`). |
| `tests/` | Offline unit tests and fixtures for both sites. |

## Stash actions

Scene actions cover URL, name, fragment and query-fragment lookups for both
hosts. EMPFlix scene URLs accept `/<locale>/<category>/<slug>/video<id>`,
`/video/<id>`, `/videos/<slug>-<id>.html` and `player.empflix.com/video/<id>`
links; TNAFlix uses `/<category>/<slug>/video<id>` and
`player.tnaflix.com/video/<id>`. Scene metadata includes the title, canonical
URL, artwork, upload date, duration, description, categories, tags and tagged
performers. Title lookups search both sites and fetch the best matching scene
page so tags, description and performers are populated, not just the search
row.

Performer actions cover URL, name and fragment lookups on both hosts, returning
the name, canonical profile URL and artwork when present. EMPFlix slug variants
(snake case and CamelCase) are tried before falling back to search.

## CLI

```bash
python3 youngtek_scraper.py scene "https://www.empflix.com/<category>/<slug>/video<id>"
python3 youngtek_scraper.py scene "https://www.tnaflix.com/<category>/<slug>/video<id>"
python3 youngtek_scraper.py search "petite blonde teen"
python3 youngtek_scraper.py model "Riley Reid"
python3 youngtek_scraper.py --site tnaflix models "Lacey Starr"
python3 youngtek_scraper.py batch urls.txt --out scenes.jsonl
python3 youngtek_scraper.py --site empflix --index
```

`--site empflix|tnaflix` restricts name lookups or index discovery to one site.

## Proxy

Proxy order: `--proxy`, `YOUNGTEK_PROXY`, the host-specific `EMPFLIX_PROXY` or
`TNAFLIX_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` (upper or
lower case). `NO_PROXY` is honoured.

## yt-dlp

Both local extractors ship in this package:

- `EMPFlixIE` accepts locale-prefixed scene URLs, legacy
  `/videos/...html` links, `/video/<id>` pages and
  `player.empflix.com/video/<id>` embeds. It exposes the signed 720p–144p MP4
  sources from the inline player and falls back to
  `/ajax/video-player/<id>` on older pages.
- `TNAFlixIE` accepts `/<category>/<slug>/video<id>` URLs and
  `player.tnaflix.com/video/<id>` embeds, reading the inline signed MP4
  sources and the legacy `.fid` XML layout.

```bash
yt-dlp "https://www.empflix.com/<category>/<slug>/video<id>"
yt-dlp "https://www.tnaflix.com/<category>/<slug>/video<id>"
```

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded page fragments and tests never touch the network.

## Limitations

- EMPFlix scene pages mark only the uploader profile badge; cast is not linked
  from those pages, so EMPFlix scene lookups do not return performers.
- Performer profiles expose the name and image but little or no biography.
- Youngtek sites are adult sites (18+). Respect their terms of service.

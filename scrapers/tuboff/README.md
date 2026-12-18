# tuboff.com scraper

Stash scene and performer metadata and a standalone Python CLI/script scraper
for **tuboff.com**.

## Files

| File | Purpose |
| --- | --- |
| `tuboff.yml` | Stash script scraper. |
| `tuboff_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `tuboff.yml` and `tuboff_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://www.tuboff.com/<id>/`, or search by
   title/filename. Performers work from `/pornstars/<slug>/` and by name.

Scene pages publish schema.org `VideoObject` metadata plus visible Cast, Tags,
Added and Video Length rows. The scraper returns the title, description,
artwork, date, duration, performers, tags and the linked channel as studio.
Performer pages return the performer name and URL.

## yt-dlp

The scene page exposes a direct signed MP4 in its `<video>` element and in the
`VideoObject` `contentUrl`. yt-dlp's bundled generic extractor already reads
and downloads it, so this package ships no local yt-dlp plugin.

```bash
yt-dlp "https://www.tuboff.com/<id>/"
```

## Standalone CLI

```bash
python3 tuboff_scraper.py scene "https://www.tuboff.com/<id>/"
python3 tuboff_scraper.py search "scene title"
python3 tuboff_scraper.py performer "https://www.tuboff.com/pornstars/<slug>/"
python3 tuboff_scraper.py performers "Performer Name"
python3 tuboff_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

The site's search form GETs `/search/?q=<query>`. Results are rendered as
`thumbnail-content` cards with a title and thumbnail. A query with no matches
returns no matching card; lookups use title similarity so unrelated fallback
results are ignored.

Performer lookup derives the direct `/pornstars/<slug>/` URL from the name.

## Proxy

Proxy order: `--proxy`, `TUBOFF_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Limitations

- Performer pages do not publish an avatar or biography, so only the name and
  URL are returned.
- Tag and channel pages are listings only; tags and the studio are read from
  scene pages.
- The studio comes from the channel link in the scene page's related-video
  pagination and may be absent on some scenes.
- tuboff.com is an adult site (18+). Respect its terms of service.

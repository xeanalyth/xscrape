# Rocco Siffredi scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **roccosiffredifilms.com** (and the French mirror,
`roccosiffredi.fr`).

## Files

| File | Purpose |
| --- | --- |
| `roccosiffredifilms.yml` | Stash script scraper for both sites. |
| `roccosiffredifilms_scraper.py` | Next.js scraper for roccosiffredifilms.com plus Gamma/Algolia support for legacy roccosiffredi.com; standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/roccosiffredifilms.py` | yt-dlp plugin (`RoccoSiffrediFilmsIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `roccosiffredifilms.yml` and `roccosiffredifilms_scraper.py` into your
   Stash scrapers directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://www.roccosiffredifilms.com/watch/<id>`, a
   localised `/it/watch/<id>` URL, or by title/filename. Performers work from
   `/actor/<slug>` and by name.

It also supports the legacy `roccosiffredi.com` Gamma site (`/en/video/`,
`/en/photo/`, `/en/dvd/`, `/en/pornstar/`) through the public Algolia catalogue,
including galleries and groups.

Scene pages publish a schema.org `VideoObject` graph and a Next.js React Server
Components payload. The payload supplies duration, release date, series,
director, cast, categories and the trailer URL. Actor pages publish a schema.org
`Person`. No browser is needed.

Site search is a Next.js server action. The scraper calls that action directly,
so `sceneByName` and `performerByName` return real search results instead of
the static search page shell.

## Install the yt-dlp plugin

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://www.roccosiffredifilms.com/watch/<id>"
```

The site exposes its 4K trailer as a plain MP4 on `trailers-fame.gammacdn.com`.
Full scene downloads require a site membership, so the extractor returns the
trailer. The plugin honours yt-dlp's normal `--proxy` and proxy environment
handling.

## Standalone CLI

```bash
python3 roccosiffredifilms_scraper.py scene \
  "https://www.roccosiffredifilms.com/watch/<id>"
python3 roccosiffredifilms_scraper.py search "Budapest"
python3 roccosiffredifilms_scraper.py model \
  "https://www.roccosiffredifilms.com/actor/<name>"
python3 roccosiffredifilms_scraper.py models "Kelly Stafford"
python3 roccosiffredifilms_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `ROCCOSIFFREDIFILMS_PROXY`, `ROCCO_PROXY`,
`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (upper or lower case). `NO_PROXY` is
honoured for environment proxies. `curl` handles HTTP(S) and SOCKS proxies.

The site is reachable through the configured proxy from this host. Its CDN
trailer files also work through the proxy.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- The extractor returns the publicly available trailer, not the members-only
  full scene.
- Actor pages expose name, image, biography and gender; birth date,
  measurements and aliases are not published consistently.
- The site search server-action id can change when the site redeploys. The
  scraper uses the current id and rediscovers it from the Next.js runtime if it
  stops working.
- roccosiffredifilms.com is an adult site (18+). Respect its terms of service.

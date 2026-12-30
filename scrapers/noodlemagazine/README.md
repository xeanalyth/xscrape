# Noodlemagazine network scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for the Noodlemagazine mirror network:

- `noodlemagazine.com` (including `adult.noodlemagazine.com`)
- `mat6tube.com`
- `ukdevilz.com`
- `tyler-brown.com` / BrownPorn (including `18.tyler-brown.com`; the legacy
  `waterdamagesandiego.org` domain redirects here)
- `exporntoons.net` (including `hot.exporntoons.net`)
- `actionviewphotography.com`

All of the sites share the same video IDs and catalogue, the same pvvstream
media CDN, the same `/watch/<owner>_<video>` scene routes, `/video/<term>`
search and tag routes, and the same OpenGraph/Yandex metadata fields. Five
domains serve the classic server-rendered template; actionviewphotography.com
serves a newer React/Next.js template over the same backend data. This package
replaces the earlier standalone UkDevilz package so one scraper answers for
every mirror.

## Community check

A search of the installed community scraper collection and the upstream
community collection found no scraper covering any of the network domains, so
this package does not supersede a community scraper. The earlier `ukdevilz`
xscrape package is superseded via `supersedes.xscrape`.

## Files

| File | Purpose |
| --- | --- |
| `noodlemagazine.yml` | Stash script scraper for all network domains. |
| `noodlemagazine_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/noodlemagazine.py` | yt-dlp plugin (`NoodleMagazineIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `noodlemagazine.yml` and `noodlemagazine_scraper.py` into your Stash
   scrapers directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://<network-host>/watch/<owner>_<video>`, or
   search by title/filename.

Scene actions are `sceneByURL`, `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment`. Scene pages expose the title, OpenGraph thumbnail,
upload date, duration and tag links (with the `video:tag` meta fallback); those
tags are returned with the scene. Search results include the card thumbnail so
Scrape Orchestrator title-search candidates show artwork. There are no
performer, studio or group pages on the network, so only scene actions are
provided.

## Install the yt-dlp plugin

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://<network-host>/watch/<owner>_<video>"
```

The plugin reads the signed MP4 qualities (144p through 1080p where offered)
from the classic page's inline `window.playlist` object or the newer
actionviewphotography.com `const p = {"globals": {"playlist": ...}}` bootstrap,
fetches the page for fresh URLs and sends the page as the `Referer` to the
media CDN.

## Standalone CLI

```bash
python3 noodlemagazine_scraper.py scene \
  "https://<network-host>/watch/<owner>_<video>"
python3 noodlemagazine_scraper.py search "scene title"
python3 noodlemagazine_scraper.py batch urls.txt --out scenes.jsonl
```

## Search

The search form sends the query to `/video/<query>` (spaces as `+` or
`%20`); tag listings use the same route. The scraper reads the classic
`item_link` cards and the actionviewphotography.com `nm-video-card` cards for
title, thumbnail and duration. A 404 is treated as an empty result set.

## Proxy

Proxy order: `--proxy`, `NOODLEMAGAZINE_PROXY`, legacy `UKDEVILZ_PROXY`,
`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (upper or lower case). `NO_PROXY` is
honoured for environment proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Limitations

- Scene pages do not publish performers, a studio or a usable description, so
  those fields are omitted. Tags and the page's own title are returned.
- There are no performer, studio or group pages on the network, so the package
  provides scene actions only.
- The network is adult-only (18+). Respect its terms of service.

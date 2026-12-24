# PornDoe scraper and yt-dlp plugin

Stash metadata scraper and yt-dlp extractor for **porndoe.com** scenes and
performers.

PornDoe rejects plain HTTP clients with `403`. Both parts of this package use
Chrome impersonation (`curl_cffi`) when fetching pages, and the Stash script
keeps a persistent session so cookies from a watch page are available to the
player manifest endpoint.

## Files

| File | Purpose |
| --- | --- |
| `porndoe.yml` | Stash script scraper configuration. |
| `porndoe_scraper.py` | Parser, CLI, batch tool and Stash script scraper. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/porndoe.py` | yt-dlp extractor plugin. |
| `tests/` | Offline tests and trimmed live-page fixtures. |

Install `porndoe.yml` and `porndoe_scraper.py` in the same Stash scrapers
directory, or make the script path absolute in the YAML.

Install the extractor with the repository installer:

```bash
./install.sh --no-stash
```

## URL forms

- Scene: `https://porndoe.com/watch/<id>`
- Embed: `https://porndoe.com/embed/<id>`
- Locale subdomain: `https://br.porndoe.com/watch/<id>` (also `de`, `es`,
  `fr`, `it`)
- Locale path variant: `https://porndoe.com/br/watch/<id>` — normalised to the
  matching subdomain, because PornDoe itself returns `410` for the path form.
- Performer: `https://porndoe.com/pornstars-profile/<slug>`

## Stash actions

`porndoe.yml` provides:

- `sceneByURL`
- `sceneByQueryFragment`
- `sceneByName`
- `sceneByFragment`
- `performerByURL`
- `performerByName`
- `performerByFragment`

Scene search uses the site's section search routes (`/str/search`,
`/m2f/search`, `/gay/search`) instead of `/search`, which is protected by a
Cloudflare challenge. File scraping strips PornDoe/XXX/downloader noise from the
filename before searching. `sceneByName` returns search cards; Stash then calls
`sceneByQueryFragment` with the chosen URL.

## Fields

Scene: title, details (when the site provides a description distinct from the
title), image, URL, date, duration, studio (channel), performers and tags
(categories plus tags). The high-resolution player poster is preferred over the
390×219 JSON-LD thumbnail when `/service/index.json` is available.

Performer: name, image, birthdate, country, ethnicity, measurements, height,
weight, hair colour, eye colour and bio, where the profile/bio provides them.
PornDoe's profile table only exposes age, birth place, measurements and
ethnicity; height/weight/hair/eyes are parsed from prose when clearly stated.

## Player / yt-dlp formats

The watch player loads `/service/index.json`. Its `player.sources` groups are
mapped as follows:

| Group | Example | yt-dlp format id |
| --- | --- | --- |
| `hls` | `.../hls/video-720p-hd-2500.m3u8` | `hls-720p` (`m3u8_native`) |
| `mp4` | `.../video-720p-hd-2500.mp4?...` | `http-720p` |
| `deo` | `.../video-1080p-hd-6000.mp4?...` | `http-1080p` |

Signup-only entries (`"type": "link"`) are skipped. If the watch manifest has no
formats, the extractor falls back to `/service/embed.json` (normally a single
480p source).

## Cookies

The player and `/service/*.json` endpoints work best with the cookies set by
the watch page (for example `instance_token`). They are kept in the shared
persistent jar documented in [docs/COOKIES.md](https://github.com/xeanalyth/xscrape/blob/main/docs/COOKIES.md), so a token obtained
during one scrape is available to the next process.

## Proxy handling

PornDoe's edge rejects the shared datacenter proxy with Cloudflare 403s, so both
scrapers use direct egress by default. `PORNDOE_PROXY` overrides the proxy for
the Stash scraper; `PORNDOE_USE_GLOBAL_PROXY=1` restores the inherited
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` behaviour. `socks5://` is rewritten to
`socks5h://` and `socks4://` to `socks4a://`, so DNS is resolved by the proxy
in containers. A `curl` subprocess fallback keeps SOCKS proxies working when
`curl_cffi` is missing.

The yt-dlp extractor mirrors that policy: with a yt-dlp proxy configured it
sends the page and manifest requests directly, honours `PORNDOE_PROXY` when
set (`direct`/`none`/`off` forces direct), and uses the global yt-dlp proxy
again when `PORNDOE_USE_GLOBAL_PROXY=1`.

## CLI

```bash
python3 porndoe_scraper.py scene https://porndoe.com/watch/<id>
python3 porndoe_scraper.py search "Everything Lana"
python3 porndoe_scraper.py performer https://porndoe.com/pornstars-profile/<name>-<id>
python3 porndoe_scraper.py performers "Lana Rhoades"
python3 porndoe_scraper.py batch urls.txt --out scenes.jsonl
```

## Tests

```bash
python3 -m pytest porndoe/tests -q
```

The tests never touch the network. They exercise the parsers, Stash actions,
CLI protocol, URL normalisation, proxy normalisation and yt-dlp format/metadata
extraction with trimmed fixtures captured from live pages.

## Limitations

- `/search` is behind a Cloudflare challenge. The scraper uses the section
  search routes instead, which currently return normal HTML.
- The `1080p HD` HLS entry is signup-only on many pages; the direct 1080p `deo`
  MP4 entry is used when available.
- PornDoe changes markup periodically. The parsers prefer JSON-LD and the
  player JSON, and only fall back to HTML links for tags/categories.

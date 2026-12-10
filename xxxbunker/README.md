# XXXBunker scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **xxxbunker.com**.

## Files

| File | Purpose |
| --- | --- |
| `xxxbunker.yml` | Stash script scraper. |
| `xxxbunker_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/xxxbunker.py` | yt-dlp plugin (`XXXBunkerIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `xxxbunker.yml` and `xxxbunker_scraper.py` into your Stash scrapers
directory, then reload scrapers in **Settings → Metadata Providers**.

Scenes work from numeric (`/10612459`) and slug (`/lovely_latina_...`) URLs, or
by title/filename.

The `/pornstars` A-Z index is a name catalogue (name, photo, video count), but
each entry links to a `/search/<name>` video listing rather than a profile page.
`performerByName` and `performerByFragment` look names up in the index and
return name + image. There is no `performerByURL`. The index occasionally serves
a reCAPTCHA traffic-verification page to proxied requests; the scraper reports
that as an error instead of returning a false miss.

## yt-dlp

```bash
mkdir -p ~/.config/yt-dlp/plugins/xxxbunker
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/xxxbunker/yt_dlp_plugins
yt-dlp "https://xxxbunker.com/10612459"
```

The plugin fetches the scene page for metadata, then the `/player/<id>` page
for the direct MP4 sources.

## CLI

```bash
python3 xxxbunker_scraper.py scene https://xxxbunker.com/10612459
python3 xxxbunker_scraper.py search "latina"
python3 xxxbunker_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `XXXBUNKER_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies. `curl` handles
HTTP(S) and SOCKS proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- No upload date is published on scene pages.
- Tags are the visible keyword/category list.
- XXXBunker is an adult site (18+). Respect its terms of service.

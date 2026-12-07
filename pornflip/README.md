# PornFlip.com scraper

Metadata scrapers for [Stash](https://stashapp.cc) for **pornflip.com** scenes
and performers, plus a standalone Python CLI and a yt-dlp extractor plugin.

PornFlip is server-rendered. Video pages carry a JSON-LD `VideoObject` block, a
server-rendered details block (pornstars, categories, tags, related channels)
and an HTML5 player source. Current player sources are HLS "URLset" master
playlists; older pages used a DASH manifest. The yt-dlp plugin supports both,
plus direct MP4/WebM sources.

## Files

| File | Purpose |
| --- | --- |
| `pornflip.yml` | Stash script-scraper configuration. |
| `pornflip_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `yt_dlp_plugins/extractor/pornflip.py` | yt-dlp plugin (`PornFlipIE`, overrides the bundled extractor). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and HTML/JSON fixtures. |

## Package manifest

`version` is the first 8 characters of the SHA-256 of the manifest files
concatenated in list order (`pornflip.yml` + `pornflip_scraper.py`). `date` is
UTC in Stash's `YYYY-MM-DD HH:MM:SS` format.

```bash
cd pornflip
cat pornflip.yml pornflip_scraper.py | sha256sum | cut -c1-8   # version
date -u '+%Y-%m-%d %H:%M:%S'                                  # date
```

`source_repository` is empty for a locally managed package.

## Install the Stash scraper

1. Copy `pornflip.yml` and `pornflip_scraper.py` into Stash's scrapers
   directory (usually `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene or performer from a PornFlip URL, or use the query dialog.

Supported actions: `sceneByURL`, `sceneByName`, `sceneByQueryFragment`,
`sceneByFragment`, `performerByURL`, `performerByName`, `performerByFragment`.

Scene URLs include canonical `/<id>/<slug>`, `/<id>/pc/<slug>`, `/v/<id>`,
`/sv/<id>` and `/embed/<id>`. Filename lookups strip downloader noise such as
`PornFlip.com` and `XXX Videos`, then search the site title index.

## Standalone CLI

```bash
python3 pornflip_scraper.py scene https://www.pornflip.com/47Z1KrGKJmS/two-young-damsels-smooching-and-sharing-his-large-dick
python3 pornflip_scraper.py search "Scene title - PornFlip.com - XXX Videos"
python3 pornflip_scraper.py performer https://www.pornflip.com/pornstar/Chanel-Preston
python3 pornflip_scraper.py performers chanel
python3 pornflip_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. The `--stash <action>` mode reads a JSON fragment on
stdin and writes a JSON fragment (or array) on stdout.

## Proxy / TLS

Proxy precedence: `--proxy`, `PORNFLIP_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `socks5://` is normalised to `socks5h://`
(remote DNS) and `socks4://` to `socks4a://`. Proxied requests use `curl`, which
handles HTTP(S) and SOCKS, including credentials.

Requests use a Chrome User-Agent. If PornFlip ever returns a Cloudflare-style
challenge, the scraper retries with `curl_cffi` and Chrome TLS impersonation; if
`curl_cffi` is unavailable it raises a clear error explaining how to install it.

## Downloading with yt-dlp

```bash
mkdir -p ~/.config/yt-dlp/plugins/pornflip
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/pornflip/yt_dlp_plugins
yt-dlp "https://www.pornflip.com/47Z1KrGKJmS/two-young-damsels-smooching-and-sharing-his-large-dick"
```

The plugin extracts the HLS variants (or DASH/direct media when present),
title, description, date, duration, thumbnail, uploader/channel, pornstars,
categories and tags. It does not download media during metadata extraction.

## Tests

```bash
python3 -m pytest pornflip/tests -q
```

The tests use recorded pages in `tests/fixtures/` and monkeypatched downloads;
they never touch the network.

## Limitations

- PornFlip's markup and player can change without notice.
- Performer pages expose only name, portrait and URL; there is no bio data.
- Only public metadata is scraped; media is not downloaded.
- 18+ site. Respect its terms of service and avoid aggressive request rates.

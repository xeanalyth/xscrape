# WapBold scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **wapbold.net**. Legacy `wapbold.com` scene URLs are rewritten to
the live `.net` host; the `.com` apex currently fails TLS and its `www` host
serves a parked page.

## Files

| File | Purpose |
| --- | --- |
| `wapbold.yml` | Stash script scraper. |
| `wapbold_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/wapbold.py` | yt-dlp plugin (`WapBoldIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install

Copy `wapbold.yml` and `wapbold_scraper.py` into your Stash scrapers directory,
then reload scrapers in **Settings → Metadata Providers**.

Scenes work from `/download-sex-videos/...` URLs or by title/filename. WapBold
hosts XVideos embeds and has no WapBold performer catalogue, so performer
actions are not provided.

## yt-dlp

```bash
mkdir -p ~/.config/yt-dlp/plugins/wapbold
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/wapbold/yt_dlp_plugins
yt-dlp "https://wapbold.net/download-sex-videos/..."
```

The plugin returns both the direct MP4 `contentUrl` and the XVideos HLS
`embedUrl` when present.

## CLI

```bash
python3 wapbold_scraper.py scene "https://wapbold.net/download-sex-videos/..."
python3 wapbold_scraper.py search "latina"
python3 wapbold_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `WAPBOLD_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment proxies. `curl` handles
HTTP(S) and SOCKS proxies.

## Tests

```bash
python3 -m pytest -q
```

Fixtures are recorded pages and tests never touch the network.

## Limitations

- No performer metadata: the source is an XVideos embed.
- Tags are the site's visible tag list, not a separate category taxonomy.
- The site can change its JSON-LD or player markup without notice.
- WapBold is an adult site (18+). Respect its terms of service.

## Performer catalogue

None. `/pornstars`, `/models`, `/actors`, `/actresses`, `/stars` and `/channels`
return 404 on `wapbold.net` (the `.com` apex is parked). The site is a
blog-style aggregator of XVideos embeds with category/tag pages only.

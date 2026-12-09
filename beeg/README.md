# beeg.com scraper

Stash scene metadata, a yt-dlp extractor and a standalone Python CLI/script
scraper for **beeg.com**.

## Files

| File | Purpose |
| --- | --- |
| `beeg.yml` | Stash script scraper. |
| `beeg_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/beeg.py` | yt-dlp plugin (`BeegIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `beeg.yml` and `beeg_scraper.py` into your Stash scrapers directory
   (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://beeg.com/<id>`, `/-<id>` or `/video/<id>`.

Performer actions use Beeg people tags: `performerByURL` accepts
`/tag/<slug>`, and `performerByName`/`performerByFragment` use the WebSocket
search to find people tags and their videos.

Scene data comes from the public Externulls fact API:

```text
https://store.externulls.com/facts/file/<id>
```

It provides title, duration, creation date, owner/studio, performers, tags and
thumbnail.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/beeg
ln -sfn "$PWD/yt_dlp_plugins" \
  ~/.config/yt-dlp/plugins/beeg/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://beeg.com/1277207756"
```

This replaces the older built-in yt-dlp extractor, which expects an
`hls_resources` map that Beeg no longer returns. The new plugin uses the
current `/video/play_url/<id>` descriptor and builds the HLS URL from it.

## Standalone CLI

```bash
python3 beeg_scraper.py scene "https://beeg.com/1277207756"
python3 beeg_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `BEEG_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded API responses in `tests/fixtures/` and never touch the
network.

## Limitations

- `sceneByName` uses Beeg's WebSocket search service to find matching
  tags/people, then returns scenes from those tags. It installs the
  `websockets` dependency into the xscrape venv on first use.
- Performer pages are not exposed as first-class pages; performers are taken
  from the fact API person tags.
- The site canonicalises some ids with a leading zero
  (`beeg.com/-0275526492479294`). The Externulls API only accepts the integer
  form, so the plugin strips leading zeros for API calls and keeps the original
  id in the output.
- Beeg is an adult site (18+). Respect its terms of service.

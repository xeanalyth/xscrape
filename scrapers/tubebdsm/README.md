# Tube BDSM scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **tubebdsm.com**.

Tube BDSM is an aggregator. It has no per-video pages: every card links to
`/out/?l=<token>`, where the token is a base64-encoded CBOR/MessagePack blob
containing the destination URL. The downloader gets the destination URL; the
scraper decodes it, reads the destination page (title, description, date,
duration, image and tags), and enriches the result with the Tube BDSM card
(performers and source site) when the search returns the same destination.

## Files

| File | Purpose |
| --- | --- |
| `tubebdsm.yml` | Stash script scraper. |
| `tubebdsm_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/tubebdsm.py` | yt-dlp plugin (`TubeBdsmIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `tubebdsm.yml` and `tubebdsm_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://www.tubebdsm.com/out/?l=...`, or by
   title/filename. Performers work from `/pornstar/<slug>` and by name.

The scraper decodes the token, parses the destination page and, when Tube BDSM
search returns a card for the same destination, adds its performers and source
site. A card that does not decode back to the same destination is ignored, so
a similar title cannot attach unrelated metadata. The standalone CLI also
accepts a destination video URL directly; Stash URL matching still uses the
Tube BDSM `/out/` links.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/tubebdsm
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/tubebdsm/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://www.tubebdsm.com/out/?l=..."
```

The plugin decodes the token and delegates the destination URL to yt-dlp's
regular extractors. Direct media destinations are returned directly.

## Standalone CLI

```bash
python3 tubebdsm_scraper.py decode "https://www.tubebdsm.com/out/?l=..."
python3 tubebdsm_scraper.py scene "https://www.tubebdsm.com/out/?l=..."
python3 tubebdsm_scraper.py search "step dad"
python3 tubebdsm_scraper.py model https://www.tubebdsm.com/pornstar/<name>
python3 tubebdsm_scraper.py batch out-links.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `TUBEBDSM_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` is used for proxied requests and supports HTTP(S) and SOCKS.

Tube BDSM is behind Cloudflare and may challenge non-browser clients. A normal
browser User-Agent is sent; if challenges persist, use a session/network that
can already open the site.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- The destination page is the source for description, date, duration and tags.
  Some partner sites gate or challenge non-browser clients, in which case only
  the fields embedded in the Tube BDSM card are available.
- Performers and source site come from the Tube BDSM card and are only used
  when the card decodes back to the same destination URL.
- Destination URLs can point at sites that yt-dlp does not support.
- Scraping by title trusts Tube BDSM relevance order; the script prefers an
  exact normalised title match when one exists.
- Tube BDSM is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

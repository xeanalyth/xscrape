# xHamster tools

Two independent integrations for **xhamster.com** live in this folder:

- a **yt-dlp extractor plugin** (`yt_dlp_plugins/extractor/xhamster.py`), and
- a **Stash metadata scraper** (`xhamster.yml` + `xhamster_scraper.py`).

They share the site knowledge but nothing else; install the one you need.

## Files

| Path | Purpose |
| --- | --- |
| `yt_dlp_plugins/extractor/xhamster.py` | yt-dlp plugin (`XHamsterIE`). |
| `xhamster.yml` | Stash scraper definition, using the Python script for all actions. |
| `xhamster_scraper.py` | Stash script scraper and standalone CLI. |
| `manifest` | Stash package manifest for `xhamster.yml` + `xhamster_scraper.py`. |
| `tests/test_xhamster_ytdlp.py` | Offline tests for the yt-dlp plugin. |
| `tests/test_xhamster_stash.py` | Offline tests for the Stash scraper. |
| `tests/fixtures/` | Recorded `window.initials` data used by both suites. |

---

# yt-dlp plugin

## Why it exists

The bundled yt-dlp xHamster extractor requests a Chrome impersonation target.
On a fresh venv without `curl_cffi`, it warns:

```text
WARNING: [XHamster] The extractor is attempting impersonation, but no
impersonate target is available.
ERROR: [XHamster] ...: No video formats found!
```

Even with impersonation, some US/datacenter IPs get an age-verification page
whose desktop `window.initials.xplayerSettings` is `null`. The mobile page still
contains the encrypted HLS sources, so this plugin:

1. fetches the desktop page without impersonation for title, tags and scene
   metadata;
2. if no formats are found, fetches the same page with an Android user agent;
3. deciphers the mobile player's HLS URLs with the bundled extractor's existing
   `_ByteGenerator` implementation.

It also picks the largest scene thumbnail available (`1280x720` where the page
provides it, rather than the small `16:9` crop). If the video page and its mobile
fallback only expose the signed `s(w:16,h:9)` crop, the plugin looks the video
up in the site search and uses the `1280x720` `imageURL` from the matching
result. A few very old uploads have no larger source image on xHamster, so they
keep the site's small thumbnail.

Since late 2026 the player also encrypts its source URLs as a base64 variant
instead of the older hex ciphertext. The plugin supports both. If xHamster
rotates the key table that ships in its player bundle, extraction retries once
with the table discovered from the current `xplayer.js`.

yt-dlp 2026.12.09 replaced its own hex ciphertext code with the base64 scheme,
so the plugin now decrypts hex sources itself (`_decipher_legacy_hex`) instead
of delegating to the bundled extractor. Older pages and embedded players still
serve hex, and the upstream base64 decoder raises on it.

The plugin also carries a local `_fixup_formats` fallback so it works with
yt-dlp releases that predate that helper. It was audited against 2026.12.09.

## Install

Copy (or symlink) the plugin package into a yt-dlp plugin directory:

```bash
mkdir -p ~/getdown/plugins/xhamster
cp -r yt_dlp_plugins ~/getdown/plugins/xhamster/
```

Confirm it was loaded:

```bash
~/getdown/.venv/bin/yt-dlp --verbose --simulate '<xhamster url>' 2>&1 \
  | grep 'Extractor Plugins'
# [debug] Extractor Plugins: ... XHamsterIE (local)
```

Reload getdown after updating this plugin. getdown imports yt-dlp plugins once
at startup, so a running daemon keeps the old module in memory and keeps
reporting `No video formats found` until it reloads:

```bash
curl -fsS -X POST http://127.0.0.1:7093/api/reload-plugins
# {"result": "restarting"}
```

The endpoint re-execs the daemon in place and requeues active downloads, so no
sudo is needed. `sudo systemctl restart getdown` is the fallback if the API is
unavailable.

## Use

```bash
~/getdown/.venv/bin/yt-dlp -F 'https://xhamster.com/videos/...'
~/getdown/.venv/bin/yt-dlp 'https://xhamster.com/videos/...'
```

Supported pages include `/videos/<slug>-<id>`, `/videos/<id>`, legacy
`/movies/<id>/...html`, `m.xhamster.com`, `xhaccess.com`, and the mirror domains
listed in the bundled extractor.

---

# Stash scraper

The scraper uses `window.initials` on the video page:

- `videoModel` / `videoEntity` for title, description, date, duration, views,
  thumbnail, uploader and channel (studio);
- `videoTagsComponent.tags` for categories, tags and pornstars;
- `videoEntity.pornstarModels` as a performer fallback;
- `searchResult.videoThumbProps` for scene search;
- `infoComponent` / `aboutMeComponent` for performer pages.

When the desktop page is an age wall, the script retries with the mobile user
agent. No third-party Python packages are required.

## Install

```bash
mkdir -p /data/stash/config/scrapers/xscrape/xhamster
cp xhamster.yml xhamster_scraper.py /data/stash/config/scrapers/xscrape/xhamster/
```

Then in Stash: **Settings → Metadata Providers → Reload scrapers**.

## Images

Scene images are chosen from every thumbnail the page exposes and the largest
one wins: typically `1280x720` from the video model or search results,
`640x360` from the player, and smaller `320x180`/`16x9` crops as a last resort.

Performer portraits are different: the profile page only exposes a signed
`16:9` avatar crop (`s(w:16,h:9)`). The scraper also reads the performer search
suggestions, which link to the original square image (usually `480x480`), and
uses that instead.

## Matching

- **Scene URL** — exact scene metadata.
- **Scrape by name** — searches xHamster by title and returns matching scenes.
- **Scrape / auto-tag on a file** — extracts an id from `Title [id].mp4` or
  JDownloader names, then falls back to a title search.
- **Performer URL** — name, image, gender, country, ethnicity, hair/eye colour,
  height, weight, measurements, tattoos and piercings.

## Standalone CLI

```bash
python3 xhamster_scraper.py scene 'https://xhamster.com/videos/...'
python3 xhamster_scraper.py search 'scene title'
python3 xhamster_scraper.py performer 'https://xhamster.com/pornstars/...'
python3 xhamster_scraper.py batch urls.txt --out scenes.jsonl
```

Proxy support follows the environment: `XHAMSTER_PROXY` / `--proxy`, then
`HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper or lower case). SOCKS proxies
use `curl`.

## Tests

```bash
python3 -m pytest tests/
```

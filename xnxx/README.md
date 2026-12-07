# XNXX.com scraper

Metadata scrapers for [Stash](https://stashapp.cc) for **xnxx.com** scenes and
performers, plus a standalone Python CLI and batch tool.

xnxx.com is server-rendered HTML rather than a JSON API. Scene metadata comes
from the page's schema.org `VideoObject` JSON-LD block, the visible metadata
rows and the `window.xv.conf` JavaScript object, which also carries the
performer list that is not rendered as links. No browser or Chrome driver is
required.

## Files

| File | Purpose |
| --- | --- |
| `xnxx.yml` | Stash YAML scraper (recommended). |
| `xnxx-script.yml` | Optional wrapper that runs the Python script instead. |
| `xnxx_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/` | Offline unit tests and recorded page fixtures. |

Install **one** of `xnxx.yml` or `xnxx-script.yml`, not both: they declare the
same URLs and Stash will report a scraper conflict.

## Package manifest

`manifest` is Stash's installed-package manifest format:

```yaml
id, name, metadata, version, date, requires, source_repository, files
```

It describes the installable **pure YAML** scraper (`files: [xnxx.yml]`).
`xnxx-script.yml` is an alternative, not an additional scraper: Stash loads
every `.yml` file recursively under its scrapers path, so do not install both
scrapers in the same path.

- `version` is the first 8 characters of the SHA-256 of `xnxx.yml`.
- `date` is UTC in Stash's `YYYY-MM-DD HH:MM:SS` format.
- Set `source_repository` to the published `index.yml` URL when hosting this as
  a Stash package source. It is empty for a locally managed package.

After editing `xnxx.yml`, refresh the manifest values:

```bash
sha256sum xnxx.yml | cut -c1-8   # version
date -u '+%Y-%m-%d %H:%M:%S'     # date
```

## Install the pure YAML scraper

1. Copy `xnxx.yml` into your Stash scrapers directory, usually:
   - Linux/macOS: `~/.stash/scrapers/`
   - Windows: `%USERPROFILE%\.stash\scrapers\`
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene or performer from an xnxx.com URL, or use the query dialog.

## Matching

- **Scene URL** (`https://www.xnxx.com/video-<id>/<slug>`) — exact metadata.
  `https://www.xnxx.com/embedframe/<id>` is accepted too.
- **Scrape by name** in the scene query dialog — searches xnxx.com by title and
  returns matching scenes; selecting one loads the full metadata.
- **Scrape / auto-tag on a file** — Stash sends the file's base name. The
  scraper strips the extension, embedded yt-dlp/JDownloader ids, site branding
  (`XNXX.COM`) and downloader noise (`XXX Videos`), then searches by the
  remaining title.

The pure YAML scraper takes the first site-relevance result for a filename
search and only fills the fields present on the search results page (title,
URL, image). The Python script extracts an embedded video id first (yt-dlp's
`Title [1ivs5yd9].mp4`, JDownloader's `1ivs5yd9_Title.mp4`), fetches the full
video page, and only falls back to a title search when no id is present. It
therefore also fills performers, tags, studio and date during auto-tagging.

Performer pages are matched by URL (`https://www.xnxx.com/pornstar/<slug>`).
xnxx has no public performer search endpoint, so `performerByName` is not
provided; use a performer URL, or the script scraper's URL-based lookup.

## Standalone Python CLI

No third-party Python packages are needed. `curl` is only required when a proxy
is configured.

```bash
# Scene from URL or encoded id
python3 xnxx_scraper.py scene https://www.xnxx.com/video-1ivs5yd9/step_dad_proves_i_m_not_a_lesbian_-_familytherapy
python3 xnxx_scraper.py scene 1ivs5yd9

# Search by title; marks the best match
python3 xnxx_scraper.py search "Step Dad Proves I'm Not A Lesbian"

# Performer from URL or profile slug
python3 xnxx_scraper.py performer https://www.xnxx.com/pornstar/alex_adams69
python3 xnxx_scraper.py performer alex_adams69

# Many scenes: one URL or id per line, write JSONL
python3 xnxx_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `scene` and `performer` print fragments in the shape
Stash accepts for script scrapers.

### Proxy / geoblocking

If xnxx.com is blocked, point the scraper at a proxy. It honours the same proxy
environment Stash runs with, in this order:

1. `--proxy` command-line option
2. `XNXX_PROXY`
3. `HTTPS_PROXY` / `https_proxy`
4. `HTTP_PROXY` / `http_proxy`
5. `ALL_PROXY` / `all_proxy`

```bash
export XNXX_PROXY='socks5h://user:password@host:1080'
python3 xnxx_scraper.py scene 1ivs5yd9
```

`NO_PROXY`/`no_proxy` is honoured for environment-derived proxies; an explicit
`--proxy` always wins. `curl` is used for proxied requests and supports HTTP(S)
and SOCKS proxies. The proxy is never hard-coded in the files.

When Stash runs `xnxx_scraper.py` as a script scraper, it inherits Stash's
environment, so setting `XNXX_PROXY` (or `HTTP_PROXY`) for the Stash service is
enough.

> **Stash's own HTTP client is different:** Go uses `HTTPS_PROXY` for `https://`
> URLs and `HTTP_PROXY` only for `http://` URLs. If your environment defines
> only `HTTP_PROXY`, the pure-YAML scraper's requests to xnxx.com will not be
> proxied by Stash. Use the script scraper (`xnxx-script.yml`) in that case.

### Optional Stash script scraper

`xnxx-script.yml` uses `xnxx_scraper.py` for every action. Keep the YAML and
the script in the same directory (or edit the `script:` paths to absolute
paths), and install only this YAML **instead of** `xnxx.yml`. In script mode the
Python process reads a JSON fragment on stdin and writes JSON on stdout.

The script scraper is the better choice for auto-tagging: it resolves ids in
file names and fetches the full scene page for title matches, so performers and
tags are populated. It has no name-only performer lookup (xnxx does not expose
one).

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- xnxx.com's HTML can change without notice; the parser is defensive and falls
  back between JSON-LD, Open Graph tags and visible metadata.
- Performer pages expose a display name, profile URL, avatar and sex only. There
  is no birthdate, measurements or biography to scrape.
- The site has no performer name-search endpoint, so `performerByName` is
  intentionally absent.
- Only public scene/performer metadata is scraped; media is not downloaded.
- Some content and search results may be geo-restricted. Use the proxy support
  if needed.
- xnxx.com is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

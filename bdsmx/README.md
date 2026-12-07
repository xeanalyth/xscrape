# BDSMX.com scraper

Metadata scrapers for [Stash](https://stashapp.cc) for **bdsmx-porn.com** scenes and
performers, a yt-dlp extractor plugin, a standalone Python CLI and a batch tool.

BDSMX.com is a JavaScript single-page app: the HTML shell is empty and every
page is populated from a public JSON API. These scrapers read that API directly,
so no browser, Chrome driver or CDP is required.

## Files

| File | Purpose |
| --- | --- |
| `bdsmx.yml` | Stash YAML scraper (recommended). |
| `bdsmx-script.yml` | Optional wrapper that runs the Python script instead. |
| `bdsmx_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `yt_dlp_plugins/extractor/bdsmx.py` | yt-dlp plugin (`BdsmxIE`). |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/` | Offline unit tests and API fixtures. |

Install **one** of `bdsmx.yml` or `bdsmx-script.yml`, not both: they declare
the same URLs and Stash will report a scraper conflict.

## Package manifest

`manifest` is Stash's installed-package manifest format:

```yaml
id, name, metadata, version, date, requires, source_repository, files
```

It describes the installable **pure YAML** scraper plus its Python helper
(`files: [bdsmx.yml, bdsmx_scraper.py]`). `bdsmx-script.yml` is an
alternative, not an additional scraper: Stash loads every `.yml` file
recursively under its scrapers path, so do not install both scrapers in the
same path.

- `version` is the first 8 characters of the SHA-256 of `bdsmx.yml` +
  `bdsmx_scraper.py`, so script changes also bump the package version.
- `date` is UTC in Stash's `YYYY-MM-DD HH:MM:SS` format.
- Set `source_repository` to the published `index.yml` URL when hosting this as
  a Stash package source. It is empty for a locally managed package.

After editing either file, refresh the manifest values:

```bash
cat bdsmx.yml bdsmx_scraper.py | sha256sum | cut -c1-8   # version
date -u '+%Y-%m-%d %H:%M:%S'                                # date
```

## Install the pure YAML scraper

1. Copy `bdsmx.yml` into your Stash scrapers directory, usually:
   - Linux/macOS: `~/.stash/scrapers/`
   - Windows: `%USERPROFILE%\.stash\scrapers\`
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene or performer from a bdsmx-porn.com URL, or use the query dialog.

## Matching by full title

- **Scene URL** (`https://bdsmx-porn.com/video/<id>/<slug>/`) — exact
  metadata from the video API. `/embed/<id>` URLs also work.
- **Scrape by name** — searches bdsmx-porn.com by title and returns matching scenes;
  selecting one loads the full metadata.
- **Scrape / auto-tag on a file** — strips the extension and downloader noise
  (`bdsmx-porn.com`, `XXX Videos`, bracket/parenthesis variants), percent-encodes
  reserved characters and searches for the remaining title.

The pure YAML scraper takes the first site-relevance result for a filename
search. The Python script also extracts an embedded numeric id from names such
as `Title [245159].mp4` or `245159_Title.mp4`, normalises
punctuation and whitespace, and prefers an exact title match.

Performer matching works by URL (`https://bdsmx-porn.com/pornstar/<dir>/`) and
by name (the site's suggestion endpoint).

### Tags and categories

Scenes carry `categories` (broad, present on almost every scene) and sometimes
`tags` (granular, mostly on newer user uploads). The pure YAML scraper uses
`categories` because `tags` is often empty. The Python script combines both and
removes duplicates.

## Standalone Python CLI

No third-party Python packages are needed. `curl` is only required when a proxy
is configured.

```bash
# Scene from URL or numeric id
python3 bdsmx_scraper.py scene https://bdsmx-porn.com/video/245159/full-length-danni-jones-teases-cock-handjob-edge-cum-oiled-up-post-cum-jerking-danni2427-mature-milf-cougar/

# Search by full title; marks the best match
python3 bdsmx_scraper.py search "Full Length Danni Jones Teases Cock Handjob Edge Cum Oiled Up Post..."

# Performer from URL or directory name
python3 bdsmx_scraper.py model https://bdsmx-porn.com/pornstar/danni-jones/
python3 bdsmx_scraper.py models "Danni Jones"

# Many scenes: one URL or id per line, write JSONL
python3 bdsmx_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `scene` and `model` print fragments in the shape
Stash accepts for script scrapers.

### Proxy / geoblocking

Proxy order: `--proxy`, `BDSMX_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment-derived proxies. `curl` is
used for proxied requests and supports HTTP(S) and SOCKS proxies.

> **Stash's own HTTP client is different:** Go uses `HTTPS_PROXY` for `https://`
> URLs and `HTTP_PROXY` only for `http://` URLs. If your environment defines
> only `HTTP_PROXY`, the pure-YAML scraper's requests will not be proxied by
> Stash. Use the script scraper (`bdsmx-script.yml`) in that case.

### Optional Stash script scraper

`bdsmx-script.yml` uses `bdsmx_scraper.py` for every action. Install only this
YAML **instead of** `bdsmx.yml`. In script mode the Python process reads a JSON
fragment on stdin and writes JSON on stdout.

## Downloading with yt-dlp

A yt-dlp extractor plugin lives in [`yt_dlp_plugins`](yt_dlp_plugins). Install
it once from this folder:

```bash
mkdir -p ~/.config/yt-dlp/plugins/bdsmx
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/bdsmx/yt_dlp_plugins
```

Then download directly:

```bash
yt-dlp "https://bdsmx-porn.com/video/245159/full-length-danni-jones-teases-cock-handjob-edge-cum-oiled-up-post-cum-jerking-danni2427-mature-milf-cougar/"
```

The plugin resolves the site's JSON metadata and the player's
`/api/videofile.php` download URL, so no browser or DownloadHelper is needed.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded API responses in `tests/fixtures/` and never touch the
network.

## Limitations

- The JSON endpoints are unofficial and can change without notice.
- Only public scene/performer metadata is scraped; media is not downloaded.
- The public download endpoint usually serves one low-resolution MP4.
- Some content may be geo-restricted. Use the proxy support if needed.
- The YAML filename search trusts the site's relevance order. Use the Python
  script if you need strict exact-title matching.
- bdsmx-porn.com is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

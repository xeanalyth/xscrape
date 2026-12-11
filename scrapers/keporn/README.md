# KePorn.com scraper

Metadata scrapers for [Stash](https://stashapp.cc) for **keporn.com** scenes and
performers, a yt-dlp extractor plugin, a standalone Python CLI and a batch tool.

KePorn.com is a JavaScript single-page app: the HTML shell is empty and every
page is populated from a public JSON API. These scrapers read that API directly,
so no browser, Chrome driver or CDP is required.

## Files

| File | Purpose |
| --- | --- |
| `keporn.yml` | Stash script scraper. |
| `keporn_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `yt_dlp_plugins/extractor/keporn.py` | yt-dlp plugin (`KepornIE`). |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/` | Offline unit tests and API fixtures. |

## Package manifest

`manifest` is Stash's installed-package manifest format:

```yaml
id, name, metadata, version, date, requires, source_repository, files
```

It describes the installable script scraper plus its Python helper
(`files: [keporn.yml, keporn_scraper.py]`).

- `version` is a compact UTC timestamp (`YYYYMMDD.HHMMSS`) that matches `date`,
  so a changed package gets a newer version.
- `date` is UTC in Stash's `YYYY-MM-DD HH:MM:SS` format. Stash compares this
  field when deciding whether to update an installed package.
- `content_hash` is the SHA-256 of `keporn.yml` + `keporn_scraper.py`, used to
  detect changes without bumping unchanged packages.
- Set `source_repository` to the published `index.yml` URL when hosting this as
  a Stash package source. It is empty for a locally managed package.

After editing packaged files, refresh the manifest values from the
repository root:

```bash
python3 builder/bump_manifest_versions.py
```

## Install the scraper

1. Copy `keporn.yml` into your Stash scrapers directory, usually:
   - Linux/macOS: `~/.stash/scrapers/`
   - Windows: `%USERPROFILE%\.stash\scrapers\`
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene or performer from a keporn.com URL, or use the query dialog.

## Matching by full title

- **Scene URL** (`https://keporn.com/videos/<id>/<slug>/`, or the same path on
  `https://f1.keporn.com/`) — exact metadata from the video API. `/embed/<id>`
  URLs also work.
- **Scrape by name** — searches keporn.com by title and returns matching scenes;
  selecting one loads the full metadata.
- **Scrape / auto-tag on a file** — strips the extension and downloader noise
  (`keporn.com`, `XXX Videos`, bracket/parenthesis variants), percent-encodes
  reserved characters and searches for the remaining title.

The Python script also extracts an embedded numeric id from names such
as `Title [191530].mp4` or `191530_Title.mp4`, normalises
punctuation and whitespace, and prefers an exact title match.

Performer matching works by URL (`https://keporn.com/model/<dir>/`, also
reachable through `f1.keporn.com`) and by name (the site's suggestion endpoint).

### Tags and categories

Scenes carry `categories` (broad, present on almost every scene) and sometimes
`tags` (granular, mostly on newer user uploads). The Python script combines `categories` and `tags` and removes duplicates.

## Standalone Python CLI

No third-party Python packages are needed. `curl` is only required when a proxy
is configured.

```bash
# Scene from URL or numeric id
python3 keporn_scraper.py scene https://keporn.com/videos/<id>/<slug>/

# Search by full title; marks the best match
python3 keporn_scraper.py search "I Wont Tell - Abella Danger"

# Performer from URL or directory name
python3 keporn_scraper.py model https://keporn.com/model/<name>_<id>/
python3 keporn_scraper.py models "Abella Danger"

# Many scenes: one URL or id per line, write JSONL
python3 keporn_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `scene` and `model` print fragments in the shape
Stash accepts for script scrapers.

### Proxy / geoblocking

Proxy order: `--proxy`, `KEPORN_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY`. `NO_PROXY` is honoured for environment-derived proxies. `curl` is
used for proxied requests and supports HTTP(S) and SOCKS proxies.

### Stash script scraper

`keporn.yml` uses `keporn_scraper.py` for every action. Keep the YAML and the
script in the same directory (or edit the `script:` paths to absolute paths).
In script mode the Python process reads a JSON fragment on stdin and writes
JSON on stdout.

## Downloading with yt-dlp

A yt-dlp extractor plugin lives in [`yt_dlp_plugins`](yt_dlp_plugins). Install
it once from this folder:

```bash
mkdir -p ~/.config/yt-dlp/plugins/keporn
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/keporn/yt_dlp_plugins
```

Then download directly:

```bash
yt-dlp "https://keporn.com/videos/<id>/<slug>/"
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
- keporn.com is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

# Vxxx.com scraper

Metadata scrapers for [Stash](https://stashapp.cc) for **vxxx.com** scenes and
performers, plus a standalone Python CLI and batch tool.

vxxx.com is a JavaScript single-page app: the HTML shell is empty and every
page is populated from a public JSON API. These scrapers read that API directly,
so no browser, Chrome driver or CDP is required.

## Files

| File | Purpose |
| --- | --- |
| `vxxx.yml` | Stash script scraper. |
| `vxxx_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `yt_dlp_plugins/extractor/vxxx.py` | yt-dlp plugin (`VxxxIE`). |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/` | Offline unit tests and API fixtures. |

## Package manifest

`manifest` is Stash's installed-package manifest format:

```yaml
id, name, metadata, version, date, requires, source_repository, files
```

It describes the installable script scraper plus its Python helper
(`files: [vxxx.yml, vxxx_scraper.py]`).

- `version` is a compact UTC timestamp (`YYYYMMDD.HHMMSS`) that matches `date`,
  so a changed package gets a newer version.
- `date` is UTC in Stash's `YYYY-MM-DD HH:MM:SS` format. Stash compares this
  field when deciding whether to update an installed package.
- `content_hash` is the SHA-256 of `vxxx.yml` + `vxxx_scraper.py`, used to
  detect changes without bumping unchanged packages.
- Set `source_repository` to the published `index.yml` URL when hosting this as
  a Stash package source. It is empty for a locally managed package.

After editing packaged files, refresh the manifest values from the
repository root:

```bash
python3 builder/bump_manifest_versions.py
```

## Install the scraper

1. Copy `vxxx.yml` into your Stash scrapers directory, usually:
   - Linux/macOS: `~/.stash/scrapers/`
   - Windows: `%USERPROFILE%\.stash\scrapers\`
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene or performer from a vxxx.com URL, or use the query dialog.

## Matching by full title

The downloader names files after the full scene title, so the scraper supports
title lookup in three ways:

- **Scene URL** (`https://vxxx.com/video-<id>/`) — exact metadata from the video
  API. The older `/videos/<id>/<slug>/` and `/embed-<id>/` forms also match.
- **Scrape by name** in the scene query dialog — searches vxxx.com by title and
  returns matching scenes; selecting one loads the full metadata.
- **Scrape / auto-tag on a file** — Stash sends the file's base name. The
  scraper strips the extension and downloader noise (`Vxxx.com`, `XXX Videos`,
  bracket/parenthesis variants), percent-encodes reserved characters and
  searches vxxx.com for the remaining title.

The Python script normalises punctuation and whitespace and prefers an
exact title match, then a prefix match, so it is more forgiving when filenames
are close but not identical.

Performer matching also works by URL (`https://vxxx.com/pornstar/<dir>/`) and
by name (the site's suggestion endpoint).

## Standalone Python CLI

No third-party Python packages are needed. `curl` is only required when a proxy
is configured.

```bash
# Scene from URL or numeric id
python3 vxxx_scraper.py scene https://vxxx.com/video-<id>/

# Search by full title; marks the best match
python3 vxxx_scraper.py search "A Positive Pregnancy Test"

# Performer from URL or directory name
python3 vxxx_scraper.py model https://vxxx.com/pornstar/<name>_<id>/
python3 vxxx_scraper.py models cherry

# Many scenes: one URL or id per line, write JSONL
python3 vxxx_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `scene` and `model` print fragments in the shape
Stash accepts for script scrapers.

### Proxy / geoblocking

If vxxx.com is blocked, point the scraper at a proxy. It honours the same
proxy environment Stash runs with, in this order:

1. `--proxy` command-line option
2. `VXXX_PROXY`
3. `HTTPS_PROXY` / `https_proxy`
4. `HTTP_PROXY` / `http_proxy`
5. `ALL_PROXY` / `all_proxy`

```bash
export HTTP_PROXY='socks5h://user:password@host:1080'
python3 vxxx_scraper.py scene 146609
```

`NO_PROXY`/`no_proxy` is honoured for environment-derived proxies; an explicit
`--proxy` always wins. `curl` is used for proxied requests and supports HTTP(S)
and SOCKS proxies. The proxy is never hard-coded in the files.

When Stash runs `vxxx_scraper.py` as a script scraper, it inherits Stash's
environment, so setting `HTTP_PROXY` for the Stash service is enough.

### Stash script scraper

`vxxx.yml` uses `vxxx_scraper.py` for every action. Keep the YAML and the
script in the same directory (or edit the `script:` paths to absolute paths).
In script mode the Python process reads a JSON fragment on stdin and writes
JSON on stdout.

When Stash invokes the script it inherits the Stash service environment, so
`HTTP_PROXY`/`HTTPS_PROXY` are picked up automatically. `VXXX_PROXY` is an
optional site-specific override.

## Downloading with yt-dlp

A yt-dlp extractor plugin for vxxx.com lives in
[`yt_dlp_plugins`](yt_dlp_plugins). Install it once from this folder:

```bash
mkdir -p ~/.config/yt-dlp/plugins/vxxx
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/vxxx/yt_dlp_plugins
```

Then download directly:

```bash
yt-dlp "https://vxxx.com/video-<id>/"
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
- Some content may be geo-restricted. Use the proxy support if needed.
- The YAML filename search trusts the site's relevance order. Use the Python
  script if you need strict exact-title matching.
- vxxx labels its scene tags as "categories"; both the script and the yt-dlp
  plugin copy them into tags.
- vxxx.com is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

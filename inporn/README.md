# InPorn.com scraper

Metadata scrapers for [Stash](https://stashapp.cc) for **inporn.com** scenes and
performers, a yt-dlp extractor plugin, a standalone Python CLI and a batch tool.

inporn.com is a JavaScript single-page app: the HTML shell is empty and every
page is populated from a public JSON API. These scrapers read that API directly,
so no browser, Chrome driver or CDP is required.

## Files

| File | Purpose |
| --- | --- |
| `inporn.yml` | Stash YAML scraper (recommended). |
| `inporn-script.yml` | Optional wrapper that runs the Python script instead. |
| `inporn_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `yt_dlp_plugins/extractor/inporn.py` | yt-dlp plugin (`InpornIE`). |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/` | Offline unit tests and API fixtures. |

Install **one** of `inporn.yml` or `inporn-script.yml`, not both: they declare
the same URLs and Stash will report a scraper conflict.

## Package manifest

`manifest` is Stash's installed-package manifest format:

```yaml
id, name, metadata, version, date, requires, source_repository, files
```

It describes the installable **pure YAML** scraper plus its Python helper
(`files: [inporn.yml, inporn_scraper.py]`). `inporn-script.yml` is an
alternative, not an additional scraper: Stash loads every `.yml` file
recursively under its scrapers path, so do not install both scrapers in the
same path.

- `version` is the first 8 characters of the SHA-256 of `inporn.yml` +
  `inporn_scraper.py`, so script changes also bump the package version.
- `date` is UTC in Stash's `YYYY-MM-DD HH:MM:SS` format.
- Set `source_repository` to the published `index.yml` URL when hosting this as
  a Stash package source. It is empty for a locally managed package.

After editing either file, refresh the manifest values:

```bash
cat inporn.yml inporn_scraper.py | sha256sum | cut -c1-8   # version
date -u '+%Y-%m-%d %H:%M:%S'                                # date
```

## Install the pure YAML scraper

1. Copy `inporn.yml` into your Stash scrapers directory, usually:
   - Linux/macOS: `~/.stash/scrapers/`
   - Windows: `%USERPROFILE%\.stash\scrapers\`
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene or performer from an inporn.com URL, or use the query dialog.

## Matching by full title

The downloader names files after the full scene title, so the scraper supports
title lookup in three ways:

- **Scene URL** (`https://inporn.com/video/<id>/<slug>/`) — exact metadata from
  the video API. `/videos/<id>/` and `/embed/<id>` URLs also work.
- **Scrape by name** in the scene query dialog — searches inporn.com by title
  and returns matching scenes; selecting one loads the full metadata.
- **Scrape / auto-tag on a file** — Stash sends the file's base name. The pure
  YAML scraper strips the extension and downloader noise (`InPorn.com`,
  `XXX Videos`, bracket/parenthesis variants), percent-encodes reserved
  characters and searches inporn.com for the remaining title.

The pure YAML scraper takes the first site-relevance result for a filename
search. The Python script also extracts an embedded numeric id from names such
as `Title [1314319].mp4` or `1314319_Title.mp4`, normalises punctuation and
whitespace, and prefers an exact title match. That makes it more reliable for
downloads named by yt-dlp or JDownloader.

Performer matching works by URL (`https://inporn.com/pornstar/<dir>/`) and by
name (the site's suggestion endpoint).

### Tags and categories

inporn scenes carry two kinds of labels:

- `categories` — broad, present on almost every scene (e.g. `MILF`, `POV`).
- `tags` — granular, mostly on newer user uploads.

The pure YAML scraper uses `categories` because `tags` is often empty. The
Python script combines both and removes duplicates.

## Standalone Python CLI

No third-party Python packages are needed. `curl` is only required when a proxy
is configured.

```bash
# Scene from URL or numeric id
python3 inporn_scraper.py scene https://inporn.com/video/1314319/watch-comely-and-porn-with-abella-dangers-abella-danger-and-manuel-ferrara/

# Search by full title; marks the best match
python3 inporn_scraper.py search "Watch Comely And Porn With Abella Dangers"

# Performer from URL or directory name
python3 inporn_scraper.py model https://inporn.com/pornstar/abella-danger_16336/
python3 inporn_scraper.py models abella

# Many scenes: one URL or id per line, write JSONL
python3 inporn_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `scene` and `model` print fragments in the shape
Stash accepts for script scrapers.

### Proxy / geoblocking

If inporn.com is blocked, point the scraper at a proxy. It honours the same
proxy environment Stash runs with, in this order:

1. `--proxy` command-line option
2. `INPORN_PROXY`
3. `HTTPS_PROXY` / `https_proxy`
4. `HTTP_PROXY` / `http_proxy`
5. `ALL_PROXY` / `all_proxy`

```bash
export HTTP_PROXY='socks5h://user:password@host:1080'
python3 inporn_scraper.py scene 1314319
```

`NO_PROXY`/`no_proxy` is honoured for environment-derived proxies; an explicit
`--proxy` always wins. `curl` is used for proxied requests and supports HTTP(S)
and SOCKS proxies. The proxy is never hard-coded in the files.

When Stash runs `inporn_scraper.py` as a script scraper, it inherits Stash's
environment, so setting `HTTP_PROXY` for the Stash service is enough.

> **Stash's own HTTP client is different:** Go uses `HTTPS_PROXY` for `https://`
> URLs and `HTTP_PROXY` only for `http://` URLs. If your environment defines
> only `HTTP_PROXY`, the pure-YAML scraper's requests to inporn.com will not be
> proxied by Stash. Use the script scraper (`inporn-script.yml`) in that case.

### Optional Stash script scraper

`inporn-script.yml` uses `inporn_scraper.py` for every action. Keep the YAML and
the script in the same directory (or edit the `script:` paths to absolute
paths), and install only this YAML **instead of** `inporn.yml`. In script mode
the Python process reads a JSON fragment on stdin and writes JSON on stdout.

## Downloading with yt-dlp

A yt-dlp extractor plugin for inporn.com lives in
[`yt_dlp_plugins`](yt_dlp_plugins). Install it once from this folder:

```bash
mkdir -p ~/.config/yt-dlp/plugins/inporn
ln -sfn "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/inporn/yt_dlp_plugins
```

Then download directly:

```bash
yt-dlp "https://inporn.com/video/1314319/watch-comely-and-porn-with-abella-dangers-abella-danger-and-manuel-ferrara/"
```

The plugin resolves the site's JSON metadata and the player's
`/api/videofile.php` download URL, so no browser or DownloadHelper is needed.
The decoded `/get_file/...` URL redirects to a short-lived CDN URL.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded API responses in `tests/fixtures/` and never touch the
network.

## Limitations

- The JSON endpoints are unofficial and can change without notice.
- Only public scene/performer metadata is scraped; media is not downloaded.
- The public download endpoint usually serves one low-bitrate MP4 (`_lq.mp4`),
  even when the source file is larger. Higher-quality files may require an
  account or a different endpoint.
- Some content may be geo-restricted. Use the proxy support if needed.
- The YAML filename search trusts the site's relevance order. Use the Python
  script if you need strict exact-title matching.
- inporn.com is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.

# xscrape

A collection of Stash scrapers and yt-dlp extractors, plus the shared
`xscrape_common` runtime.

## Layout

```text
xscrape_common/       shared runtime, parsing and Stash protocol helpers
<site>/               individual scraper packages
tools/                build, release and maintenance tooling
docs/                 feature and classification documentation
```

## Stash installation

The published package index is:

```text
https://xeanalyth.github.io/xscrape/index.yml
```

Set the package source **local path** to `xscrape` so packages install under:

```text
<scrapers path>/xscrape/
```

Then use Stash's package manager to install all packages from the source, or
select individual site packages. Shared and family packages are installed
automatically as dependencies.

Remove or disable older xscrape/community scraper directories before switching,
so Stash does not load duplicate scrapers.

## yt-dlp

yt-dlp extractor plugins are distributed separately from the Stash packages.
Install them with:

```bash
python3 tools/install_ytdlp_plugins.py
```

By default this copies them to both:

- `~/getdown/plugins/<package>/yt_dlp_plugins`
- `~/.config/yt-dlp/plugins/<package>/yt_dlp_plugins`

## Dependencies

Stash script dependencies use the installed PythonToolsInstaller venv where
available. If it is missing or lacks a package, xscrape falls back to its own
virtualenv under the shared package.

No dependencies are installed into system site-packages.

## Licence

xscrape is licensed under the **GNU Affero General Public License v3.0 or
later**. See `LICENSE`.

Some packages are derived from or based on CommunityScrapers code. Their
original notices and attribution are retained in the relevant package files.

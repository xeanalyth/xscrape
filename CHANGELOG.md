# Changelog

User-facing changes to xscrape. Build, release and other internal tooling
changes are not listed here; see the commit history for those.

## 2026-12-11

- **Index scraper CLI.** Every site script now accepts `--index [URL]` and
  prints the content URLs and titles found on that index or home page. Live-test
  targets can be refreshed without editing the scraper; the option reuses the
  package's Stash YAML/manifest URL patterns and honours the standard proxy
  environment.
- **One installer.** `install.sh` replaces the separate scraper, container
  setup and extractor installers. Extractor-only is the default; add
  `--stash-local PATH` or `--stash-container NAME` to install Stash scrapers.
  Select packages with `--scrapers`, list coverage with `--list`, and install
  missing runtime dependencies with `--install-deps`.
- **Stash UI is the recommended way to install scrapers.** The README now
  points at Stash's own package manager first, with the script documented for
  development and direct-management setups.
- **More reliable package updates.** Stash compares each package's version and
  date, so it now detects and offers updates without re-downloading unchanged
  packages.
- **One yt-dlp extractor package.** Extractors are installed as a single
  `xscrape` package instead of one directory per site, and re-running the
  installer removes the old per-site directories.
- **Better site sessions.** A shared cookie store keeps self-issued sessions
  across restarts, improving sites that gate content behind a session. Used by
  iXXX, Rule34Video, PornDoe and BoyFriendTV.
- **BoyFriendTV** now handles the Australian age gate through FlareSolverr, and
  its yt-dlp extractor follows the current HLS source.
- **Local-first defaults.** The default Stash GraphQL endpoint is now
  `http://127.0.0.1:9999/graphql`; hosts can override it with
  `STASH_GRAPHQL_URL`.

# xscrape

A collection of Stash scrapers and yt-dlp extractors, plus the shared
`xscrape_common` runtime.

## How xscrape differs from community scrapers

Most Stash scrapers in the community collection are single-maintainer YAML/XPath
definitions, tested by hand when someone notices a site has changed. xscrape is
built to stay working without constant manual attention:

- **Full test suite and automated daily live testing.** Every package has unit
  tests covering parsing and protocol output, and the whole collection is run
  against the real sites every day by `tools/daily_plugin_tests.sh` (04:17 cron
  under `flock`). The harness calls the installed Stash scraper through GraphQL
  and the local yt-dlp extractor with `--simulate`, using real library URLs
  first and curated targets from `tools/live_targets.toml` second. Results,
  including per-target failures, land in `logs/live-tests/` and feed triage in
  `docs/BACKLOG.md`, so breakage is found by the test run instead of by a
  user. `./tools/test.sh` runs the full local suite.
- **First-class proxy support, per site and globally.** Scrapers honour the
  standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` variables (and their
  lowercase forms), and a site-specific override such as `<SITE>_PROXY` can be
  set for sites that need a particular exit point. This matters for users and
  hosts in regions the sites geo-block, age-gate or otherwise serve differently.
  Local and LAN hosts (`localhost`, `127.0.0.1`, `::1`, `10.10.0.0/16`,
  `flaresolverr`, `jellyfin`) bypass the proxy via `NO_PROXY`.
- **FlareSolverr integration where it is needed.** Sites behind Cloudflare or
  similar challenges use FlareSolverr automatically, with the URL configurable
  per package; packages that do not need it do not depend on it.
- **Script-based scrapers, not just XPath.** Parsing that YAML cannot express
  (JSON APIs, signed URLs, multi-step requests, per-site tolerances) is written
  as a Python script scraper against the shared `xscrape_common` helpers, using
  the explicit `--stash <camelCaseOperation>` convention.
- **Adoption rather than patching.** When a community scraper is found failing,
  it is rewritten and brought into xscrape instead of being patched in place;
  the community copy is moved out of the scrapers tree so only one scraper
  answers for the site.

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

By default this copies them to the standard user plugin directory:

- `~/.config/yt-dlp/plugins/<package>/yt_dlp_plugins`

A configured local daemon tree is also synced when one is present; the path is
documented in the local-only environment notes.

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

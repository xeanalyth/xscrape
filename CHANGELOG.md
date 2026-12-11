# Changelog

Public record of completed changes in xscrape. Entries are sanitised summaries
of work tracked in the local-only backlog; they contain no host-specific paths,
daemon names or deep links to adult-site pages.

## Unreleased

- Package versions are now compact UTC timestamps (`YYYYMMDD.HHMMSS`) that
  match the manifest `date`, which is the field Stash compares when deciding
  whether a package is upgradable. A `content_hash` field keeps change
  detection: `builder/bump_manifest_versions.py` updates `version`, `date` and
  `content_hash` together only when packaged files change, keeps same-second
  bumps monotonic, and migrates older hash-version manifests without forcing a
  re-download. `builder/build_release.py --check` validates the hash, the date
  format and version/date agreement.
- Host integration for a local yt-dlp daemon is now configured in the
  gitignored `.env.dev` and applied by local-only scripts rather than by the
  public installers. `install.sh` and
  `tools/install_ytdlp_plugins.py` install into the standard user plugin
  directory by default (or an explicit `--target`/`XSCRAPE_YTDLP_PLUGIN_DIR`),
  and the daemon reload step has been removed from public code. The downloader
  log path and yt-dlp binary/config used by triage tools are likewise read from
  the local env file. Caller-provided environment variables take precedence
  over `.env.dev` in both the Python and shell loaders.
- `install.sh` replaces `install.sh` and
  `stash-container-setup.sh`. One installer supports a local Stash config
  directory (`--stash-local PATH`) or a running container (`--stash-container NAME`),
  installs all scrapers or a named subset (with shared and family packages
  resolved automatically), takes `--ytdlp`/`--no-ytdlp` and `--ytdlp-dir` for
  the merged yt-dlp extractors, checks the target environment for runtime
  dependencies
  (`--install-deps` installs them in a container), and prints usage when run
  with no options. The default GraphQL endpoint is now
  `http://127.0.0.1:9999/graphql`; hosts can override it with
  `STASH_GRAPHQL_URL` in the gitignored `.env.dev`.
- Repository layout is split by audience: `install.sh` stays at the repository
  root as the single installer entry point, installer helpers and the standalone
  extractor installer live in `tools/`, build, release, test and live-test
  tooling moved to `builder/`, and log collection utilities moved to the
  gitignored `.local/` tree. The unused `install-plugins.sh` and its empty,
  untracked `plugins/` directory were removed.

- Repository layout now follows the community `scrapers-repo-template`:
  packages (including shared and family packages) live under `scrapers/`, and
  `builder/build_site.sh` builds a GitHub Pages artifact with a template-style
  `main/index.yml` plus a legacy root `index.yml` for the previous source URL.
  Publishing remains manual and manifest-driven; package zips are hosted on
  GitHub Pages with relative paths instead of GitHub Releases.
- Shared cookie store: script scrapers keep self-issued session cookies and
  imported environment overrides across process restarts in a domain-keyed
  jar, with a Netscape export for yt-dlp `--cookies`. Adopted by iXXX,
  Rule34Video, PornDoe and BoyFriendTV; `builder/cookies.py` lists, seeds,
  exports and clears the jar.
- BoyFriendTV: blocked or age-gated pages are retried through FlareSolverr with
  a warm named session, the scraper gained a `--warm` command, and the yt-dlp
  plugin now reads the current `playerConfig` HLS source.
- Documentation hygiene: committed docs no longer include local daemon or
  reference-tree details, and adult-site examples use URL shapes with
  placeholders instead of real scene, movie or performer pages.
- Moved the yt-dlp extractor research record from `IE-ROADMAP.md` to
  `docs/IE-ROADMAP.md` and generalised its environment-specific wording.
- yt-dlp extractors are now installed as one merged `xscrape` plugin package
  instead of one directory per site. `install.sh` and
  `tools/install_ytdlp_plugins.py` build the shared tree from every package's
  `yt_dlp_plugins/`, prune the per-site directories left by earlier installs,
  and refuse to install when two packages ship the same plugin filename.

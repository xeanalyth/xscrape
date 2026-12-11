# Changelog

Public record of completed changes in xscrape. Entries are sanitised summaries
of work tracked in the local-only backlog; they contain no host-specific paths,
daemon names or deep links to adult-site pages.

## Unreleased

- Host integration for a local yt-dlp daemon is now configured in the
  gitignored `.env.dev` and applied by local-only scripts rather than by the
  public installers. `install-scrapers.sh` and
  `tools/install_ytdlp_plugins.py` install into the standard user plugin
  directory by default (or an explicit `--target`/`XSCRAPE_YTDLP_PLUGIN_DIR`),
  and the daemon reload step has been removed from public code. The downloader
  log path and yt-dlp binary/config used by triage tools are likewise read from
  the local env file. Caller-provided environment variables take precedence
  over `.env.dev` in both the Python and shell loaders.

- Repository layout now follows the community `scrapers-repo-template`:
  packages (including shared and family packages) live under `scrapers/`, and
  `build_site.sh` builds a GitHub Pages artifact with a template-style
  `main/index.yml` plus a legacy root `index.yml` for the previous source URL.
  Publishing remains manual and manifest-driven; package zips are hosted on
  GitHub Pages with relative paths instead of GitHub Releases.
- Shared cookie store: script scrapers keep self-issued session cookies and
  imported environment overrides across process restarts in a domain-keyed
  jar, with a Netscape export for yt-dlp `--cookies`. Adopted by iXXX,
  Rule34Video, PornDoe and BoyFriendTV; `tools/cookies.py` lists, seeds,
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
  instead of one directory per site. `install-scrapers.sh` and
  `tools/install_ytdlp_plugins.py` build the shared tree from every package's
  `yt_dlp_plugins/`, prune the per-site directories left by earlier installs,
  and refuse to install when two packages ship the same plugin filename.

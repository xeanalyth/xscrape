# Changelog

Public record of completed changes in xscrape. Entries are sanitised summaries
of work tracked in the local-only backlog; they contain no host-specific paths,
daemon names or deep links to adult-site pages.

## Unreleased

- BoyFriendTV: blocked or age-gated pages are retried through FlareSolverr with
  a warm named session, the scraper gained a `--warm` command, and the yt-dlp
  plugin now reads the current `playerConfig` HLS source.
- Documentation hygiene: committed docs no longer include local daemon or
  reference-tree details, and adult-site examples use URL shapes with
  placeholders instead of real scene, movie or performer pages.
- Moved the yt-dlp extractor research record from `IE-ROADMAP.md` to
  `docs/IE-ROADMAP.md` and generalised its environment-specific wording.

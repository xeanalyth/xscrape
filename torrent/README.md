# Torrent scraper

Local Torrent helper.

> **Not installed by default.** `install-scrapers.sh` skips the `torrent`
> package because local torrent files are rarely used here. It remains in the
> repo if it is needed later.

## Fixes

- `scene-by-name` returns `[]` when the torrent directory is missing or empty
  instead of printing `No torrents found` (invalid JSON for Stash).
- Missing scene ids, missing torrent files and decode failures return `{}`.
- The optional `fastbencode` Rust-extension warning is suppressed; the
  pure-Python fallback is sufficient.

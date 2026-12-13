#!/usr/bin/env bash
# Build the GitHub Pages artifact for the xscrape source index.
#
# Mirrors the community scrapers-repo-template layout: the versioned index and
# package zips live under <output>/main/, so Stash can consume
#   https://<pages-host>/<repo>/main/index.yml
# A legacy <output>/index.yml with absolute paths is written alongside it so
# the previous source URL keeps working. The searchable feature page is written
# to <output>/index.html with its data in <output>/scrapers.json, matching the
# community scraper list layout.
#
# Usage:
#   ./builder/build_site.sh [pages-root]
#
# The default pages root is _site. Packages are discovered from manifests in
# scrapers/ and zipped with the same curated file list used for releases.
set -euo pipefail

here="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
outdir="${1:-_site}"

exec python3 "$here/build_release.py" --all --site --output "$outdir"

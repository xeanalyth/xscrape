#!/usr/bin/env bash
# Build the GitHub Pages artifact for the xscrape source index.
#
# Mirrors the community scrapers-repo-template layout: the versioned index and
# package zips live under <output>/main/, so Stash can consume
#   https://<pages-host>/<repo>/main/index.yml
# A legacy <output>/index.yml with absolute paths is written alongside it so
# the previous source URL keeps working. The static searchable feature page is
# copied to <output>/index.html, and only its data file
# <output>/scrapers.json is regenerated, matching the community scraper list
# layout.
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

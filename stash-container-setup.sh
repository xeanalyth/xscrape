#!/bin/sh
# Install the runtime dependencies used by the Stash script scrapers.
#
# Container updates replace the image filesystem, so rerun this after updating
# the Stash container. The scrapers themselves live on the mounted config
# volume and survive updates.
#
# Usage:
#   ./stash-container-setup.sh [container-name]
set -eu

CONTAINER="${1:-stash}"

echo "Installing curl in $CONTAINER..."
docker exec "$CONTAINER" sh -c 'command -v curl >/dev/null || apk add --no-cache curl'

echo "Installing curl_cffi in $CONTAINER..."
# The container's global SOCKS proxy needs PySocks for pip itself; disable
# proxy variables just for the install (the package index is reachable
# directly).
docker exec \
  -e HTTPS_PROXY= -e https_proxy= \
  -e HTTP_PROXY= -e http_proxy= \
  -e ALL_PROXY= -e all_proxy= \
  "$CONTAINER" \
  python3 -m pip install --no-cache-dir --break-system-packages curl_cffi

echo "Reloading Stash scrapers..."
curl -fsS --max-time 20 -X POST \
  'http://127.0.0.1:9999/graphql' \
  -H 'Content-Type: application/json' \
  -d '{"query":"mutation { reloadScrapers }"}' >/dev/null 2>&1 || true

echo "Done."

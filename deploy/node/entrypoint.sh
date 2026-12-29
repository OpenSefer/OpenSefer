#!/bin/sh
# Sync the image's built bundles/stats to where web reads them,
# then start the SSR server. Runs on every node container start;
# the clean sync keeps stale hashed bundles from accumulating in
# the shared volume across image rebuilds.
set -eu

BUNDLES_DIR=/app/static/bundles
STATS_DIR=/app/node

mkdir -p "$BUNDLES_DIR" "$STATS_DIR"
# Remove the previous sync's files (hashed names change per build).
find "$BUNDLES_DIR" -mindepth 1 -delete
cp -a /opt/opensefer-dist/bundles/. "$BUNDLES_DIR"/
cp -a /opt/opensefer-dist/stats/. "$STATS_DIR"/

exec node "$BUNDLES_DIR/server/server-bundle.js"

#!/bin/bash
# Populate the es-plugins named volume on a FRESH host so the
# elasticsearch service in deploy/docker-compose.otzar.yml can start
# with the three plugins upstream's index settings require
# (RUNBOOK.md section 4.1; provenance + checksums:
# deploy/es-plugins-manifest.json).
#
#   analysis-icu                          - Elastic's official plugin,
#                                           installed from the official
#                                           repository (version-locked
#                                           to the pinned ES image).
#   sefaria-naive-lemmatizer              - vendored zip in
#   sefaria-naive-lemmatizer-less-prefixes  deploy/es-plugins/
#                                           (Sefaria/Sefaria-ElasticSearch
#                                           release 1.1.6, stable-API).
#
# Usage: deploy/install-es-plugins.sh [repo-root]
#   repo-root defaults to this fork's checkout root (the parent of
#   deploy/). Run BEFORE `docker compose up` on a
#   fresh host, or any time the es-plugins volume is recreated.
# Idempotent: plugins already installed are skipped. The vendored
# plugins' installed jars are verified against the manifest at the
# end; a mismatch fails the script.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEPLOY_ROOT="${1:-$(cd "$HERE/.." && pwd)}"
COMPOSE="$DEPLOY_ROOT/deploy/docker-compose.otzar.yml"
[ -f "$COMPOSE" ] || { echo "no compose file at $COMPOSE" >&2; exit 1; }

# docker compose run takes its own options BEFORE the service name
# and the container command AFTER it, so callers pass compose
# options, then --, then the command:
#   run_es --entrypoint bin/elasticsearch-plugin -- list
run_es() {
  local opts=()
  while [ "$#" -gt 0 ] && [ "$1" != "--" ]; do
    opts+=("$1"); shift
  done
  shift  # drop the --
  ( cd "$DEPLOY_ROOT" && docker compose -f deploy/docker-compose.otzar.yml \
      run --rm --no-deps "${opts[@]}" elasticsearch "$@" )
}
plugin_list() {
  run_es -T --entrypoint bin/elasticsearch-plugin -- list
}
installed_plugins="$(plugin_list)"
installed() { grep -Fxq "$1" <<< "$installed_plugins"; }

python3 - "$HERE/es-plugins-manifest.json" <<'PYVERIFY'
import hashlib
import json
import sys
from pathlib import Path

manifest = Path(sys.argv[1])
for plugin in json.loads(manifest.read_text())["plugins"]:
    if plugin.get("vendored"):
        archive = manifest.parent.parent / plugin["vendored_file"]
        if hashlib.sha256(archive.read_bytes()).hexdigest() != plugin["vendored_file_sha256"]:
            sys.exit(f"Archive checksum mismatch for {archive.name}")
PYVERIFY

# analysis-icu downloads from artifacts.elastic.co - needs egress.
if installed analysis-icu; then
  echo "analysis-icu already installed - skipped"
else
  run_es --entrypoint bin/elasticsearch-plugin \
    -- install --batch analysis-icu
  echo "analysis-icu installed"
fi

for name in sefaria-naive-lemmatizer sefaria-naive-lemmatizer-less-prefixes; do
  zip="$HERE/es-plugins/$name-v1.1.6.zip"
  [ -f "$zip" ] || { echo "missing vendored zip: $zip" >&2; exit 1; }
  if installed "$name"; then
    echo "$name already installed - skipped"
  else
    run_es -v "$HERE/es-plugins:/otzar-es-plugins:ro" \
      --entrypoint bin/elasticsearch-plugin \
      -- install --batch "file:///otzar-es-plugins/$name-v1.1.6.zip"
    echo "$name installed from vendored zip"
  fi
done

# Verify: plugin list + the vendored jars' SHA256 vs the manifest.
# Hashes are taken inside the elasticsearch container, where the
# es-plugins volume is mounted.
echo "installed plugins:"
plugin_list
python3 - "$HERE/es-plugins-manifest.json" <<'PYEOF' | run_es -T --entrypoint sha256sum -- -c -
import json, sys
manifest = json.load(open(sys.argv[1]))
for plugin in manifest["plugins"]:
    if not plugin.get("vendored"):
        continue
    for fname, want in plugin["installed_files_sha256"].items():
        print(want, f"/usr/share/elasticsearch/plugins/{plugin['name']}/{fname}")
PYEOF
echo "es-plugins volume ready - now (re)start the elasticsearch service."

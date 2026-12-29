#!/usr/bin/env python
"""
init.py -- one-shot database and asset initialization for web startup.

The web service runs this on every start (see
deploy/docker-compose.otzar.yml), after ensure_mongo_indices.py and
before collectstatic/gunicorn. It replaces the manual fresh-host
steps the RUNBOOK used to require:

- Verify the JS bundles and webpack stats the node image ships are
  present. Missing assets fail startup loudly instead of booting a
  site whose pages reference bundles that do not exist.
- Apply Django migrations to the default database.
- Seed the two remote-config rows (RUNBOOK section 3.1) with
  get-or-create semantics: existing rows, including
  operator-changed values, are never overwritten.
- Apply semantic_search/sql/schema.sql to the pgvector database
  with otzar_local=on (1024-dimension bge-m3 vectors). The schema
  is idempotent; reapplying it checks the stored dimensions.

Failure policy: bundle checks, migrations, and remote-config
seeding fail closed (nonzero exit stops web startup) -- serving
without them is worse than not serving. The pgvector schema step
is fail-open like ensure_mongo_indices.py: a vector-store problem
degrades semantic search, not the whole site, so it logs loudly
with an [init] prefix and startup continues. It waits a bounded
time for pgvector to accept connections first, because compose
depends_on only orders container start.

Single-web-container assumption: concurrent web replicas racing
migrations/schema init is a Kubernetes concern, not solved here.

Run manually inside the web container with:

    python deploy/init.py
"""

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# RUNBOOK section 3.1. Bool rows store the text "0"/"1" only;
# remote_config.models.parse_value rejects anything else.
REMOTE_CONFIG_ROWS = (
    ("feature.chatbot.anonymous_enabled", "0", "bool"),
    ("feature.chatbot.anonymous_free_answers", "2", "int"),
)

REQUIRED_BUNDLES = ("static/bundles/server/server-bundle.js",)
REQUIRED_STATS = (
    "node/webpack-stats.client.json",
    "node/webpack-stats.sefaria.json",
    "node/webpack-stats.linker.v3.json",
)
CLIENT_BUNDLE_DIR = "static/bundles/client"

PGVECTOR_WAIT_SECONDS = int(os.environ.get("INIT_PGVECTOR_WAIT_SECONDS", "120"))


def log(message):
    print(f"[init] {message}", flush=True)


def check_bundles(repo_root=REPO_ROOT):
    """Fail closed unless the node image's bundles/stats are in place."""
    missing = [rel for rel in REQUIRED_BUNDLES + REQUIRED_STATS if not (repo_root / rel).is_file()]
    client_dir = repo_root / CLIENT_BUNDLE_DIR
    if not client_dir.is_dir() or not any(client_dir.glob("*.js")):
        missing.append(f"{CLIENT_BUNDLE_DIR}/*.js")
    if missing:
        raise RuntimeError(
            "JS bundles/webpack stats missing: "
            + ", ".join(missing)
            + ". The node service image builds and syncs them on start; "
            "check the node container log and rebuild it "
            "(docker compose -f deploy/docker-compose.otzar.yml build node)."
        )
    for rel in REQUIRED_STATS:
        json.loads((repo_root / rel).read_text(encoding="utf-8"))
    log("JS bundles and webpack stats present")


def seed_remote_config():
    from remote_config.models import RemoteConfigEntry

    for key, raw_value, value_type in REMOTE_CONFIG_ROWS:
        entry, created = RemoteConfigEntry.objects.get_or_create(
            key=key,
            defaults={
                "raw_value": raw_value,
                "value_type": value_type,
                "description": "Seeded by deploy/init.py (RUNBOOK section 3.1).",
            },
        )
        # Never overwrite an existing row; validate that whatever is
        # stored still parses, so a corrupt row is loud at startup.
        entry.parse_value()
        log(f"remote-config {key} {'seeded' if created else 'already present'}")


def apply_pgvector_schema():
    """Apply the pgvector schema; fail-open (see module docstring)."""
    from django.conf import settings

    db = settings.DATABASES["vector_db"]
    host, port = db["HOST"], int(db["PORT"] or 5432)
    deadline = time.time() + PGVECTOR_WAIT_SECONDS
    while True:
        try:
            with socket.create_connection((host, port), timeout=5):
                break
        except OSError as exc:
            if time.time() >= deadline:
                log(
                    f"ERROR: pgvector at {host}:{port} not reachable after "
                    f"{PGVECTOR_WAIT_SECONDS}s ({exc!r}); semantic search "
                    "schema not applied, continuing without it"
                )
                return
            log(f"waiting for pgvector at {host}:{port} ...")
            time.sleep(2)

    env = dict(os.environ, PGPASSWORD=db["PASSWORD"])
    result = subprocess.run(
        [
            "psql",
            "-h",
            host,
            "-p",
            str(port),
            "-U",
            db["USER"],
            "-d",
            db["NAME"],
            "-v",
            "ON_ERROR_STOP=1",
            "-v",
            "otzar_local=on",
            "-f",
            str(REPO_ROOT / "semantic_search/sql/schema.sql"),
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        log(
            "ERROR: pgvector schema apply failed "
            f"(psql exit {result.returncode}); semantic search may be "
            f"unavailable, continuing without it\n{result.stderr.strip()}"
        )
        return
    log("pgvector schema applied (otzar_local=on, 1024 dimensions)")


def main():
    check_bundles()

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
    import django

    django.setup()

    from django.core.management import call_command

    log("applying Django migrations")
    call_command("migrate", "--noinput", verbosity=1)
    seed_remote_config()
    try:
        apply_pgvector_schema()
    except Exception as exc:  # fail-open, see module docstring
        log(f"ERROR: pgvector schema step failed: {exc!r}; continuing without it")
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())

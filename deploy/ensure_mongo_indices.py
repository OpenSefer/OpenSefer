#!/usr/bin/env python
"""
ensure_mongo_indices.py -- create the Mongo indexes the code defines.

Why this exists: ``sefaria.system.database.ensure_indices()`` defines
~120 indexes, but historically nothing in app startup, cron, or deploy
ran it (its only caller was a one-off migration script). A database
restored or built without it silently runs with almost no indexes:
every per-segment link lookup becomes a full collection scan. On
2026-12-15 that turned a search reindex into an 8-12 day job and made
every /api/links request scan all 393k links; creating the indexes
live sped the reindex up ~150x.

The web service runs this on every start (see
deploy/docker-compose.otzar.yml), before collectstatic/gunicorn.
Properties that matter for a startup step:

- Idempotent: create_index on an existing index is a fast no-op
  (~0.25s total when everything already exists).
- Bounded wait: waits at most ENSURE_INDICES_WAIT_SECONDS (default
  120) for Mongo to accept connections, because compose depends_on
  only orders container start, not Mongo readiness.
- Fail-open: any failure is logged loudly and the script still exits
  0, so a Mongo or index problem degrades query speed instead of
  taking the site down. Per-index failures (e.g. a unique index that
  existing duplicate data cannot satisfy) are already caught and
  printed by ensure_indices() itself; the rest still get built.
- Fresh-database safe: sefaria.system.database raises at import if
  the application database does not exist yet, so this script first
  creates the placeholder collection RUNBOOK section 3.0 describes.

Run manually inside the web container with:

    python deploy/ensure_mongo_indices.py
"""

import os
import sys
import time

WAIT_SECONDS = int(os.environ.get("ENSURE_INDICES_WAIT_SECONDS", "120"))


def log(message):
    print(f"[ensure-mongo-indices] {message}", flush=True)


def main():
    started = time.time()
    try:
        from sefaria import settings
    except Exception as exc:  # settings fail closed without secrets
        log(f"ERROR: cannot import sefaria.settings: {exc!r}; skipping index creation")
        return 0

    host = getattr(settings, "MONGO_HOST", "db")
    port = int(getattr(settings, "MONGO_PORT", 27017))
    db_name = getattr(settings, "SEFARIA_DB", "sefaria")
    user = getattr(settings, "SEFARIA_DB_USER", "") or None
    password = getattr(settings, "SEFARIA_DB_PASSWORD", "") or None

    try:
        import pymongo

        client = pymongo.MongoClient(
            host,
            port,
            username=user,
            password=password,
            connectTimeoutMS=5_000,
            serverSelectionTimeoutMS=5_000,
        )
        deadline = started + WAIT_SECONDS
        while True:
            try:
                client.admin.command("ping")
                break
            except Exception as exc:
                if time.time() >= deadline:
                    log(
                        f"ERROR: Mongo at {host}:{port} not reachable after "
                        f"{WAIT_SECONDS}s ({exc!r}); skipping index creation"
                    )
                    return 0
                log(f"waiting for Mongo at {host}:{port} ...")
                time.sleep(2)

        # database.py refuses to import if the app DB does not exist;
        # the placeholder collection makes a fresh database durable
        # (RUNBOOK section 3.0).
        if db_name not in client.list_database_names():
            log(f"database {db_name!r} does not exist yet; creating placeholder collection")
            client[db_name].create_collection("_init")
        client.close()
    except Exception as exc:
        log(f"ERROR: Mongo pre-check failed: {exc!r}; skipping index creation")
        return 0

    try:
        from sefaria.system.database import ensure_indices

        ensure_indices()
    except Exception as exc:
        log(f"ERROR: ensure_indices() failed: {exc!r}; continuing without it")
        return 0

    log(f"done in {time.time() - started:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())

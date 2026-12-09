#!/usr/bin/env python3
"""fix_entity_search.py — the entity-search repair/maintenance run.

REWRITE (PNSFR-9 Phase 9, 2026-12-09): the original script is
documented in data/README.md ("Entity search indexes") and in
LIVE-VERIFICATION.md Addendum 49, but it is ABSENT from the layer
repo tree, no copy exists on the playground VPS, and the layer
repo has no git history here to recover it from. This file is a
rewrite from that spec, verified against the fork's upstream API
at the fork base (sefaria/search.py index_entities,
sefaria/model/topic.py AuthorTopic.add_pool, django_topics
TopicPool). It was NOT run against a live instance: the first live
run must check the counts it prints before the result is trusted.

What it does (the README spec):

- `load-book.py` maintains the TEXT index only. The Books,
  Authors and Topics result types on the search page
  (/api/entity-search) run on three separate ENTITY indexes —
  `topic`, `book`, `category` — which a load does NOT rebuild.
  Upstream's topic indexer (`index_topics`) indexes only the
  topics in the Django `library` TopicPool and refuses to run
  while that pool is empty; our author topics exist as Mongo
  `AuthorTopic` records, mirrored to `DjangoTopic` rows, but
  with no pool membership they are invisible to the indexer and
  to the header autocomplete.
- So this script pools every current author slug into the
  `library` TopicPool (creating the pool if absent — the same
  operation as the Django admin's add-to-pool action, applied to
  our own real author records only; no subject topics are
  created or pooled) and runs upstream's
  `index_entities(types=("topic", "book", "category"))`.
- It then prints the counts to verify: topic = number of pooled
  authors; book = number of Index records; category = number of
  categories holding >= 2 books (the category indexer refuses a
  category holding fewer, INDEX_CONTAINER_MIN).

Run it inside the web container, while no load-book run is
active:

    DJANGO_SETTINGS_MODULE=sefaria.settings PYTHONPATH=/app \
    REINDEX_ALLOW_SHARED_INDEX=true \
      python /app/otzar-data/fix_entity_search.py

Spot-check afterwards: /api/entity-search?type=author&q=<an
author> and ?type=book&q=<a title>.
"""

import os
import sys


def main():
    import django
    django.setup()

    from django_topics.models import TopicPool
    from sefaria.model.topic import AuthorTopicSet
    from sefaria.search import index_entities, library_topic_slugs
    from sefaria.system.database import db as mongo

    # ---- 1. the `library` TopicPool, created if absent.
    pool, created = TopicPool.objects.get_or_create(name="library")
    print(f"pool: 'library' {'created' if created else 'exists'}")

    # ---- 2. pool every current author slug. Only AuthorTopic
    # records are pooled — no subject topics are created here.
    authors = list(AuthorTopicSet({}))
    pooled_new, already, failed = [], [], []
    for author in authors:
        slug = author.slug
        try:
            if author.has_pool("library"):
                already.append(slug)
            else:
                author.add_pool("library")
                pooled_new.append(slug)
        except Exception as e:
            failed.append((slug, str(e)))
    print(f"authors: {len(authors)} AuthorTopic records; "
          f"{len(pooled_new)} newly pooled, {len(already)} already "
          f"in the pool"
          f"{f', {len(failed)} FAILED' if failed else ''}")
    for slug in pooled_new:
        print(f"  pooled: {slug}")
    for slug, err in failed:
        print(f"  FAILED to pool {slug}: {err}")
    if failed:
        print("ERROR: some author slugs could not be pooled — "
              "refusing to rebuild the indexes on a partial pool")
        return 1

    # ---- 3. rebuild the three entity indexes.
    print("indexing: index_entities(types="
          "(\"topic\", \"book\", \"category\")) ...")
    index_entities(types=("topic", "book", "category"))
    print("indexing: done")

    # ---- 4. verify the counts the run leaves behind.
    n_topic = len(library_topic_slugs())
    n_book = mongo.index.count_documents({})
    per_category = {}
    for doc in mongo.index.find({}, {"categories": 1}):
        for path in doc.get("categories") or []:
            per_category[path] = per_category.get(path, 0) + 1
    n_category = sum(1 for n in per_category.values() if n >= 2)
    print(f"verify: topic = {n_topic} (pooled authors)")
    print(f"verify: book = {n_book} (Index records)")
    print(f"verify: category = {n_category} (categories holding "
          f">= 2 books)")
    print("FIX ENTITY SEARCH COMPLETE")
    return 0


if __name__ == "__main__":
    sys.exit(main())

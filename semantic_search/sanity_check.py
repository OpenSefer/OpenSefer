#!/usr/bin/env python3
"""Hebrew+English retrieval sanity check for the local embedder.

Carried into the fork from the layer repo
(semantic-search/sanity_check.py, PNSFR-9) and updated for the
local BAAI/bge-m3 embedder: every returned vector must be
1024-dimensional, matching semantic_search/models.py and
semantic_search/sql/schema.sql. Pure stdlib: talks to the embedder service's /embed
endpoint and ranks a small hand-built corpus by cosine similarity
(the service returns L2-normalized vectors, so cosine = dot).

Corpus passages are short representative texts in the library's two
languages and its subject matter; each query has exactly one passage
that should rank first. Run from anywhere that can reach the
service, e.g. inside the embedder container:

  python semantic_search/sanity_check.py http://127.0.0.1:8000

Exit 0 iff every query's expected passage ranks #1.
"""

import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://embedder:8000"

DOCS = [
    # 0 — chesed / lovingkindness (English)
    "The attribute of chesed, lovingkindness, is the first of the "
    "thirteen attributes of mercy: God acts toward Israel with "
    "kindness before they sin and after they sin, bearing with them "
    "in compassion.",
    # 1 — chesed (Hebrew)
    "מידת החסד היא הראשונה מי\"ג מידות הרחמים, והקב\"ה נוהג עם "
    "ישראל בחסד וברחמים, נושא עון ועובר על פשע.",
    # 2 — remez / allusion (English)
    "The remez is the level of allusion in the fourfold method of "
    "interpretation: a hint embedded in the letters of a verse that "
    "points beyond its plain sense to a hidden meaning.",
    # 3 — remez (Hebrew)
    "הרמז הוא אחד מארבעת דרכי הפרד\"ס, רמז הנרמז באותיות הפסוק "
    "לסוד נסתר שאינו נאמר בפירוש.",
    # 4 — unrelated control (English)
    "The daily learning schedule lists the weekly Torah portion "
    "divided into seven readings, one for each day of the week.",
    # 5 — unrelated control (Hebrew)
    "סדר הלימוד היומי כולל את פרשת השבוע מחולקת לשבעה חלקים, "
    "אחד לכל יום מימי השבוע.",
]

CASES = [
    ("What is chesed, the attribute of lovingkindness?", 0),
    ("מהי מידת החסד?", 1),
    ("Explain the remez, the allusive level of interpretation", 2),
    ("מהו רמז בפירוש התורה?", 3),
    ("Tell me about lovingkindness and mercy", 0),
    ("סוד הרמז באותיות", 3),
]


def embed(texts):
    req = urllib.request.Request(
        BASE + "/embed",
        data=json.dumps({"texts": texts}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        embeddings = json.loads(r.read())["embeddings"]
    for vector in embeddings:
        if len(vector) != 1024:
            raise SystemExit(
                f"embedder returned dim {len(vector)}, expected 1024 "
                "(BAAI/bge-m3); the pgvector schema is built for 1024"
            )
    return embeddings


def main():
    doc_vecs = embed(DOCS)
    ok = True
    for query, want in CASES:
        qv = embed([query])[0]
        scores = [sum(a * b for a, b in zip(qv, dv)) for dv in doc_vecs]
        ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
        got = ranked[0]
        status = "OK " if got == want else "FAIL"
        if got != want:
            ok = False
        print(f"{status} query={query!r} want doc {want}, got doc {got} "
              f"(scores: {[round(s, 3) for s in scores]})")
    print("SANITY", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

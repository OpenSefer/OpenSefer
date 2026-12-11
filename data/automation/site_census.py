#!/usr/bin/env python
"""Report the library's segments, searchable segments and chunks by title."""
import json
import os
import sys

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")

import django  # noqa: E402

django.setup()

from collections import Counter, defaultdict
from data.embed_library_local import collect_segments_by_section
from sefaria.model import VersionSet, library


def es_text_total():
    try:
        from sefaria.search import es_client, get_new_and_current_index_names
        alias = get_new_and_current_index_names("text")["alias"]
        return es_client.count(index=alias)["count"]
    except Exception as e:  # report, never fail the census over ES
        print(f"es count unavailable: {e}", file=sys.stderr)
        return None


def main():
    from semantic_search.models import ChunkMetadata

    titles = []
    chunk_counts = Counter()
    searchable = defaultdict(set)
    for row in ChunkMetadata.unit_coverage().iterator():
        title = row["index_title"]
        chunk_counts[title] += row["embedded"]
        if row["chunks"] == row["embedded"]:
            searchable[title, row["version_title"], row["language"]].add(row["chunked_from_ref"])

    for idx in sorted(library.all_index_records(), key=lambda i: i.title):
        title = idx.title
        authors = idx.author_objects()
        author_en = authors[0].get_primary_title("en") if authors else None
        category = idx.categories[-1] if idx.categories else None
        sections = set()
        embedded_by_lang = defaultdict(set)
        segments = Counter()
        covered = Counter()
        for version in VersionSet({"title": title}):
            lang = version.language
            units = searchable[title, version.versionTitle, version.actualLanguage]
            for ref, rows in collect_segments_by_section(version).items():
                sections.add(ref)
                segments[lang] += len(rows)
                if ref in units:
                    covered[lang] += len(rows)
                    embedded_by_lang[lang].add(ref)
        titles.append({
            "title": title,
            "author_en": author_en,
            "category": category,
            "segments": segments,
            "sections_total": len(sections),
            "sections_embedded": {
                lg: len(s) for lg, s in embedded_by_lang.items()},
            "chunks": chunk_counts.get(title, 0),
            "segments_covered": covered,
        })

    totals = {
        "titles": len(titles),
        "segments_per_language": sum(
            t["segments"].get("he", 0) for t in titles),
        "segment_language_units": sum(sum(t["segments"].values()) for t in titles),
        "es_text_docs": es_text_total(),
        "chunks": sum(t["chunks"] for t in titles),
        "segments_covered_per_language": sum(
            t["segments_covered"].get("he", 0)
            + t["segments_covered"].get("en", 0) for t in titles),
    }
    print(json.dumps({"titles": titles, "totals": totals},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

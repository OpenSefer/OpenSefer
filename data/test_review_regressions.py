"""Regression tests for OpenSefer ingestion, the home shelves and search transport."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from semantic_search.embedder import EmbeddingError, LocalEmbedder


def load_script(name):
    path = Path(__file__).parent / name
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


loader = load_script("load-book.py")


def test_named_and_flat_edition_shapes():
    sections = [{"suffix": suffix, "segments": [(i, f"h{i}", f"e{i}")]}
                for i, suffix in enumerate(("1:1", "2:1", "2:2"))]
    plan = {"sections": sections, "schema_mode": "flat", "depth": 3}
    assert loader.edition_chapter(plan, "he", list) == [[["h0"]], [["h1"], ["h2"]]]
    plan.update(schema_mode="named", nodes=[{"key": "Intro", "chapters": 1, "depth": 1},
                                          {"key": "Part", "chapters": 2, "depth": 2}])
    assert loader.edition_chapter(plan, "en", list) == {"Intro": ["e0"], "Part": [["e1"], ["e2"]]}
    plan.update(schema_mode="flat", depth=2)
    assert loader.edition_chapter(plan, "en", list) == [["e0"], ["e1"], ["e2"]]


def test_external_english_files(tmp_path):
    (tmp_path / "a.txt").write_text("### a\nFirst\n")
    (tmp_path / "b.txt").write_text("### b\nSecond\n")
    texts, files = loader.parse_english_files(["*.txt", "a.txt"], tmp_path)
    assert texts == {"a": "First", "b": "Second"}
    assert len(files) == 2
    (tmp_path / "b.txt").write_text("### a\nSecond\n")
    with pytest.raises(ValueError, match="Duplicate"):
        loader.parse_english_files(["*.txt"], tmp_path)
    (tmp_path / "b.txt").write_text("### b\n")
    with pytest.raises(ValueError, match="Missing"):
        loader.parse_english_files(["*.txt"], tmp_path)


@pytest.mark.parametrize("payload", [None, {"model": "other", "embeddings": [[1] * 1024]},
                                     {"model": "BAAI/bge-m3", "embeddings": [[]]},
                                     {"model": "BAAI/bge-m3", "embeddings": [[float("nan")] * 1024]}])
def test_bad_embedding_responses(payload):
    client = LocalEmbedder()
    client.session = Mock()
    client.session.post.return_value.json.return_value = payload
    with pytest.raises(EmbeddingError):
        client.embed_text("sample", "RETRIEVAL_QUERY")


def test_nested_home_shelves():
    from sites.otzar.views import _home_shelves
    entries = [{"category": "Thought", "heCategory": "מחשבה", "contents": [
        {"category": "Mussar", "contents": [{"title": "Book & Aleph", "heTitle": "ספר",
                                           "authors": [{"he": "מחבר"}]}]}]}]
    library = Mock()
    library.get_toc_with_authors.return_value = entries
    with patch.dict("sys.modules", {"sefaria.model": SimpleNamespace(library=library)}):
        shelves = _home_shelves("he")
    assert shelves == [{"category": "מחשבה", "books": [{"title": "Book & Aleph", "he_title": "ספר",
                       "author": "מחבר", "url": "/Book_%26_Aleph"}]}]


def test_failed_embedding_replacement_preserves_searchable_unit(monkeypatch):
    """A failed vector write must roll back the deletion of yesterday's rows."""
    import sqlite3
    from contextlib import closing
    from data import embed_library_local as job

    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE searchable (value TEXT)")
        db.execute("INSERT INTO searchable VALUES ('previous text')")
        db.commit()
        chunks = Mock()
        chunks.filter.return_value = chunks
        chunks.delete.side_effect = lambda: db.execute("DELETE FROM searchable")
        chunks.values_list.return_value.distinct.return_value = []
        monkeypatch.setattr(job.ChunkMetadata.objects, "filter", lambda **_: chunks)
        monkeypatch.setattr(job.transaction, "atomic", lambda using: db if using == "vector_db" else None)
        monkeypatch.setattr(job, "VersionSet", lambda _: [SimpleNamespace(language="he", versionTitle="Ed")])
        monkeypatch.setattr(job, "get_index_context", lambda _: dict.fromkeys(
            ["primary_category", "all_categories", "composition_date", "composition_place", "era_name",
             "author_names", "author_slugs"]))
        monkeypatch.setattr(job, "get_version_context", lambda _: dict(language="he", direction="rtl",
                                                                      is_primary=True, is_source=True))
        monkeypatch.setattr(job, "get_chunk_context", lambda _: dict.fromkeys(
            ["pagerank", "associated_topic_names", "associated_topic_slugs", "linked_refs"]))
        monkeypatch.setattr(job, "collect_segments_by_section", lambda _: {"Book 1": [("Book 1:1", "edited text")]})
        monkeypatch.setattr(job, "chunk_ref_from_segments", lambda _: Mock(normal=lambda: "Book 1:1", url=lambda: "Book.1.1"))
        writer, vectors, hashes, embedder = Mock(), Mock(), Mock(), Mock()
        writer.get_indexed_unit_refs.return_value = {"Book 1"}
        vectors.upsert.side_effect = RuntimeError("interrupted write")
        embedder.embed_texts.return_value = [[1.0] + [0.0] * 1023]
        cache = {("Book 1", "Ed", "he"): job.hash_section_text("Book 1", "previous text")}
        result = job.Result()
        job.process_index(SimpleNamespace(title="Book"), embedder, writer, vectors, hashes, cache, result, False)
        assert result.failures and result.units_embedded == 0
        vectors.upsert.assert_called_once()
        hashes.upsert.assert_not_called()
        assert db.execute("SELECT value FROM searchable").fetchall() == [("previous text",)]

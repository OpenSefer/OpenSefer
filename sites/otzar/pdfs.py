# OpenSefer PDF editions — the books' printed-edition PDFs.
#
# Where they live (owner's decision, 2026-11-23): the edition PDFs
# moved out of the OpenSefer translations git repo — a new
# 10-25 MB blob for every rebuild was bloating the repo, and the
# PDFs are regenerable from the pipeline — into a plain directory
# on this host: OTZAR_PDF_DIR (operator setting, see
# ../../deploy/local-settings-additions.py block 6; in the web
# container it is the read-only ./pdfs compose volume). Each book's
# PDF is stored as <slug>.pdf, its slug being the book's workspace
# name in the translations repo.
#
# Beside the PDFs sits manifest.json — slug, stored filename,
# sha256, byte size, page count, the repo path the PDF came from,
# and the book's Sefaria title (from its workspace site.json). The
# same manifest is committed at the translations repo root as
# pdf-manifest.json; the copy here is the one this module reads.
# The manifest is re-read whenever its mtime changes, so publishing
# a new edition is: drop the PDF in the directory, refresh the
# manifest, done — no deploy, no restart.
import json
import re
from pathlib import Path

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_cache = (None, [])


def pdf_dir():
    from django.conf import settings

    raw = getattr(settings, "OTZAR_PDF_DIR", "") or "~/sefaria-otzar/pdfs"
    return Path(raw).expanduser()


def normalize_title(title):
    """Titles are matched the way the reader's URLs carry them:
    underscores for spaces, case-insensitive, whitespace collapsed."""
    return " ".join((title or "").replace("_", " ").split()).casefold()


def _books():
    global _cache
    manifest = pdf_dir() / "manifest.json"
    try:
        stat = manifest.stat()
        key = (manifest, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if key == _cache[0]:
            return _cache[1]
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("books") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    books = [row for row in rows if isinstance(row, dict)
             and isinstance(row.get("slug"), str) and _SLUG_RE.fullmatch(row["slug"])
             and isinstance(row.get("sefaria_title"), str) and row["sefaria_title"].strip()]
    _cache = key, books
    return books


def title_map():
    """{normalized Sefaria title: slug} for every book whose PDF is
    actually present in the store — a manifest row whose file was
    never delivered must not grow a link."""
    return {normalize_title(entry["title"]): entry["slug"] for entry in entries()}


def pdf_file(slug):
    """The Path of a book's PDF, or None. The slug is validated
    against the same alphabet the store's filenames use, so nothing
    outside the directory is reachable through this path."""
    if not slug or not _SLUG_RE.fullmatch(slug):
        return None
    path = pdf_dir() / f"{slug}.pdf"
    return path if path.resolve().parent == pdf_dir().resolve() and path.is_file() else None


def entries():
    """Manifest rows for books whose PDF is actually present in the
    store, with the fields the download block shows (pages, bytes)."""
    out = []
    for book in _books():
        slug = book.get("slug") or ""
        title = book.get("sefaria_title") or ""
        if pdf_file(slug):
            out.append({
                "title": title,
                "slug": slug,
                "pages": book.get("pages"),
                "bytes": book.get("bytes"),
            })
    return out

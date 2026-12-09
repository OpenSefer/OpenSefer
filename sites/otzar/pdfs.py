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
_cache = {"mtime": None, "books": []}


def pdf_dir():
    from django.conf import settings

    raw = getattr(settings, "OTZAR_PDF_DIR", "") or "~/sefaria-otzar/pdfs"
    return Path(raw).expanduser()


def normalize_title(title):
    """Titles are matched the way the reader's URLs carry them:
    underscores for spaces, case-insensitive, whitespace collapsed."""
    return " ".join((title or "").replace("_", " ").split()).casefold()


def _books():
    manifest = pdf_dir() / "manifest.json"
    try:
        mtime = manifest.stat().st_mtime
    except OSError:
        return []
    if _cache["mtime"] != mtime:
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            _cache["books"] = data.get("books") or []
        except (OSError, ValueError):
            _cache["books"] = []
        _cache["mtime"] = mtime
    return _cache["books"]


def title_map():
    """{normalized Sefaria title: slug} for every book whose PDF is
    actually present in the store — a manifest row whose file was
    never delivered must not grow a link."""
    out = {}
    for book in _books():
        slug = book.get("slug") or ""
        title = book.get("sefaria_title") or ""
        if title and _SLUG_RE.match(slug) and (pdf_dir() / f"{slug}.pdf").is_file():
            out[normalize_title(title)] = slug
    return out


def pdf_file(slug):
    """The Path of a book's PDF, or None. The slug is validated
    against the same alphabet the store's filenames use, so nothing
    outside the directory is reachable through this path."""
    if not slug or not _SLUG_RE.match(slug):
        return None
    path = pdf_dir() / f"{slug}.pdf"
    return path if path.is_file() else None


def entries():
    """Manifest rows for books whose PDF is actually present in the
    store, with the fields the download block shows (pages, bytes)."""
    out = []
    for book in _books():
        slug = book.get("slug") or ""
        title = book.get("sefaria_title") or ""
        if title and _SLUG_RE.match(slug) and (pdf_dir() / f"{slug}.pdf").is_file():
            out.append({
                "title": title,
                "slug": slug,
                "pages": book.get("pages"),
                "bytes": book.get("bytes"),
            })
    return out

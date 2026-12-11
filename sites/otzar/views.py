# OpenSefer site views.
#
# otzar_manifest: upstream serves /site.webmanifest only from the
# sefaria site package's own urls.py (reader_views.dynamic_manifest),
# and its template hardcodes the name "Sefaria Library" — on this site
# the URL 404'd while base.html links it on every page. This view is
# the Otzar package's own equivalent: same shape as upstream's
# manifest, our name, and the icons/logo files this package shadows
# under icons/library/ (see ../../LOGOS.md).
from django.http import FileResponse, Http404, JsonResponse

from sites.otzar import pdfs as otzar_pdfs


def home_page(request):
    """The library home page: masthead, a search entry into the
    site's own search, and the collection shelved by category.

    Rendered through reader.views.render_template with the same
    props the static pages get (reader.views.serve_static passes
    {"headerMode": True} and a renderStatic context), in the
    interface language's own template (templates/home/<lang>.html,
    the static/<lang>/ arrangement of the About page). The shelves
    are built from the library at request time (_home_shelves), so
    a newly loaded book appears with no code change."""
    from reader.views import render_template

    lang = request.LANGUAGE_CODE if request.LANGUAGE_CODE in ("en", "he") else "en"
    context = {"renderStatic": True, "shelves": _home_shelves(lang)}
    return render_template(request, f"home/{lang}.html", {"headerMode": True}, context)


def _home_shelves(lang):
    """The collection grouped by category, in the library's own
    table-of-contents order — the arrangement /texts shows. Each
    entry carries both titles (the templates choose which leads),
    the author in the interface language, and the book's
    index-page URL (the title with spaces as underscores, the
    shape the reader routes on). No ordering signal for a
    "recently added" arrangement exists on the index or version
    records, so the page carries the category shelves only."""
    from sefaria.model import library

    shelves = []
    for node in library.get_toc():
        books = []
        for entry in node.get("contents") or []:
            title = entry.get("title")
            if not title:
                continue
            author = ""
            try:
                index = library.get_index(title)
                author_objects = index.author_objects()
                if author_objects:
                    author = author_objects[0].get_primary_title(lang) or ""
                if not author:
                    authors = index.contents().get("authors") or []
                    if authors:
                        first = authors[0]
                        if isinstance(first, dict):
                            author = first.get(lang) or first.get("en") or first.get("he") or ""
            except Exception:
                author = ""
            books.append(
                {
                    "title": title,
                    "he_title": entry.get("heTitle") or "",
                    "author": author,
                    "url": "/" + title.replace(" ", "_"),
                }
            )
        if books:
            category = node.get("category")
            if lang == "he":
                category = node.get("heCategory") or category
            shelves.append({"category": category, "books": books})
    return shelves


def otzar_manifest(request, filename=None):
    manifest = {
        "name": "OpenSefer",
        "short_name": "OpenSefer",
        "start_url": "/",
        "scope": "/",
        "icons": [
            {
                "src": "/static/icons/library/library-192.png",
                "sizes": "192x192",
                "type": "image/png",
            },
            {
                "src": "/static/icons/library/library-512.png",
                "sizes": "512x512",
                "type": "image/png",
            },
            {
                "src": "/static/icons/library/library-maskable.png",
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
        # The brand navy of the adopted logo (sampled from the master
        # artwork; see data/build-logos.py).
        "theme_color": "#0C223A",
        "background_color": "#0C223A",
        "display": "standalone",
        "orientation": "portrait-primary",
    }
    response = JsonResponse(manifest)
    response["Content-Type"] = "application/manifest+json"
    response["Cache-Control"] = "max-age=2592000"
    return response


def pdf_editions_index(request):
    """{normalized Sefaria title: {url, pages, bytes}} for the books that have a
    printed-edition PDF in the store — the map static/otzar/pdf-link.js
    uses to decide whether the book page it is on gets a link."""
    index = {
        otzar_pdfs.normalize_title(e["title"]): {
            "url": f"/pdfs/{e['slug']}.pdf",
            "pages": e["pages"],
            "bytes": e["bytes"],
        }
        for e in otzar_pdfs.entries()
    }
    response = JsonResponse(index)
    response["Cache-Control"] = "max-age=3600"
    return response


def pdf_edition(request, slug=None):
    """Serve one book's edition PDF from the store (pdfs.py). The
    files run to tens of megabytes, so FileResponse streams them;
    the disposition is inline — the link opens the PDF in the
    reader's tab, downloading stays the browser's own affordance."""
    path = otzar_pdfs.pdf_file(slug or "")
    if path is None:
        raise Http404("No PDF edition for this book")
    response = FileResponse(open(path, "rb"), content_type="application/pdf")
    response["Content-Disposition"] = f'inline; filename="{path.name}"'
    return response

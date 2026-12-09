# OpenSefer site URLs.
# Modeled on upstream sites/generic/urls.py at the pinned commit
# (see ../../PIN): the site package contributes `site_urlpatterns`,
# which upstream mounts for the active SITE_PACKAGE.
from django.http import HttpResponseRedirect
from django.urls import path, re_path
from django.views.generic import RedirectView

import reader.views as reader_views

from sites.otzar import titles as otzar_titles
from sites.otzar import views as otzar_views

# Brand the reader's page-title suffixes ("Sefaria Library" etc. in
# tab titles) — wraps reader.views.get_page_title; see titles.py.
# Runs at URLconf import, before any request is served.
otzar_titles.install()

static_pages = [
    "terms",
    "privacy-policy",
    "updates",
]

static_pages_by_lang = [
    "about",
]

site_urlpatterns = [
    # The root path serves this package's own home page
    # (views.home_page). This entry records the intent, but at
    # this pin it cannot take effect on its own: upstream's
    # sefaria/urls_library.py registers its own path("",
    # reader_views.home) — a redirect to /texts — ahead of
    # shared_patterns, and site_urlpatterns are appended last,
    # so upstream's entry always matches first. The root route
    # is fixed natively in Phase 5 (PNSFR-9), which moves
    # upstream's path("") to after the shared_patterns include;
    # until then "/" redirects to /texts. The middleware root
    # claim the layer used to serve the home page was removed
    # in this phase (see middleware.py). /texts itself is
    # untouched.
    path("", otzar_views.home_page, name="home"),
    # The mobile slide-out menu's About entry links to
    # /mobile-about-menu (Header.jsx, hardcoded). On Sefaria's own
    # package that path is a static page; our package does not carry
    # it, so it 404s here. Owner's ruling (2026-11-11): the entry
    # should lead to the regular About page — so the legacy path
    # redirects to /about. Shape follows upstream's own /app
    # redirect in sites/sefaria/urls.py, except permanent=False:
    # a 302 stays reversible while this deployment's domain is
    # temporary. (The entry's LABEL is fixed separately, in the
    # strings webpack wrapper — overrides/strings.js.)
    re_path(r"^mobile-about-menu/?$",
            RedirectView.as_view(url="/about", permanent=False)),
    # Upstream routes the web manifest only in sites/sefaria/urls.py;
    # our package serves its own (see views.otzar_manifest).
    re_path(r"^(?P<filename>site\.webmanifest|manifest\.json)/?$",
            otzar_views.otzar_manifest),
    # The books' printed-edition PDFs: served from the on-host store
    # by our own views (see views.pdf_edition and pdfs.py);
    # index.json is the title -> URL map the PDF link on book pages
    # is placed from (static/otzar/pdf-link.js).
    re_path(r"^pdfs/index\.json$", otzar_views.pdf_editions_index),
    re_path(r"^pdfs/(?P<slug>[a-z0-9-]+)\.pdf$", otzar_views.pdf_edition),
    # Static pages, exactly as sites/sefaria/urls.py wires them at the
    # pin: reader_views.serve_static renders static/<page>.html, or
    # static/<lang>/<page>.html for the by-language list. Our content
    # comes from our own templates dir (see templates/static/ and the
    # TEMPLATES block in deploy/local-settings-additions.py).
    re_path(r"^(%s)/?$" % "|".join(static_pages), reader_views.serve_static),
    re_path(r"^(%s)/?$" % "|".join(static_pages_by_lang),
            reader_views.serve_static, {"by_lang": True}),
]

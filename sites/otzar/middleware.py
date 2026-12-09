# Otzar theme middleware — operator-level delivery for the Proof Sheet CSS.
#
# Why this exists (verified exhaustively at the pinned commit, see
# ../../LIVE-VERIFICATION.md addendum of 2026-11-11): upstream Sefaria has
# NO per-site stylesheet or script hook. Site packages are Python-only
# (settings / urls / categories); base.html's {% block css %} /
# {% block head %} can only be filled by upstream's own templates;
# STATICFILES_DIRS and template DIRS name only the project's own dirs;
# the only settings-driven <script> slots in base.html are the Google
# Tag Manager / gtag analytics IDs and the Library Assistant chatbot
# bundle URL, both purpose-built and neither usable for a theme.
#
# The user's direction (2026-11-11): deliver the theme without forking.
# This middleware is how the theme gets into the page. It is OURS — it
# lives in the Otzar site package and is switched on purely by operator
# configuration in the deployment's local_settings.py (MIDDLEWARE
# append; the canonical copy is ../../deploy/local_settings.py). No
# upstream file is edited, copied, or shadowed.
#
# What it does: for successful HTML responses, five injections —
#   0. a tiny inline <script> immediately after <head> that stamps
#      the reader's saved display-mode choice (System / Light / Dark,
#      set by the toggle in the language menus — see
#      ../../overrides/DropdownMenu.jsx) onto <html data-mode>
#      before anything is painted, so an explicit choice is in force
#      from the first frame. "System" (or no saved choice) stamps
#      nothing: the OS colour scheme then drives, live;
#   1. a tiny inline <style> immediately after <head>, painting the
#      root element with the theme's --ground colour under the theme's
#      own keying (explicit [data-mode] wins; otherwise the OS colour
#      scheme). Parsed with the first bytes of <head>, it colours the
#      canvas before any stylesheet can arrive, so the pre-theme
#      window shows a blank warm page — never upstream's styling;
#   2. a real <link rel="stylesheet"> for otzar.css just before
#      </head> — after upstream's own stylesheets, so the cascade
#      order the theme relies on is unchanged, but render-blocking:
#      the browser paints nothing until the theme has loaded;
#   3. the deferred loader <script> just before </head>, which
#      appends the font stylesheet (a font fetch must never block
#      first paint; text swaps when the faces arrive) and builds the
#      mobile menu's display-mode row.
#   4. a deferred <script> for theme/pdf-link.js just before
#      </head>, beside the loader: it places the "PDF edition" link
#      on the main page of any book whose printed-edition PDF is in
#      the on-host store (see pdfs.py). Deferred and failure-silent,
#      like the loader; it changes no upstream markup — the link is
#      added to the rendered page by the script itself.
# The middleware also answers one route: the root path "/". At
# this pin the site package cannot claim "/" through
# site_urlpatterns — upstream's sefaria/urls_library.py registers
# its own path("", reader_views.home) (a redirect to /texts) ahead
# of shared_patterns, into which site_urlpatterns are appended
# last, so upstream's entry always matches first (see the note at
# the root entry in ../urls.py). The package's home page
# (views.home_page) is therefore served from here: for exactly
# path "/", __call__ calls the view instead of the next handler.
# This middleware is appended last in MIDDLEWARE, so by the time
# __call__ runs, the request carries everything the view would
# have seen (session, interface language, active module), and the
# response still passes through _inject below and back out through
# every outer middleware. Removing the claim restores upstream's
# redirect; no other path is affected.
#
# API, static, and admin responses are left untouched.
#
# History: until 2026-11-11 (LIVE-VERIFICATION.md Addendum 30) the
# loader script also appended otzar.css itself at runtime; that
# delivery flashed upstream's original light styling on every load
# (owner report 2026-11-11 20:22), because the browser painted with
# upstream's CSS while the deferred loader was still fetching the
# theme. The <link> + inline ground above replaced it.

import re

from django.contrib.staticfiles.storage import staticfiles_storage

from sites.otzar import views as otzar_views

# Bump on every theme change. The version rides ALL injected file
# URLs (the otzar.css link and the loader and pdf-link scripts)
# because the CDN in
# front of the temporary public host caches these files for hours
# (cache-control max-age=14400 observed 2026-11-11, when a toolbar
# hide sat behind a stale cached stylesheet): a new query string is
# a new cache key, so a bumped theme takes effect immediately.
# This stamp is the single version for theme delivery — the loader
# script carries no version of its own (it only loads fonts now).
_LOADER_VERSION = "20261125.24"

# Pre-paint display-mode stamp. The display-mode contract is shared
# by three implementations and must be kept in step with the other
# two (overrides/DropdownMenu.jsx and theme/load-otzar-css.js):
# localStorage 'otzar-color-mode' ∈ system|light|dark; dark stamps
# <html data-mode="dark">, light stamps "light", system stamps
# nothing (the OS colour scheme then applies, live). Dependency-free
# and silent on any error (private browsing, blocked storage): a
# failure here must never break a page, and the un-stamped state is
# exactly today's OS-driven behaviour. This script is injected
# BEFORE the ground <style> below so the attribute already exists
# when the ground's own [data-mode] rules are parsed.
_MODE_SCRIPT = (
    "<script>(function(){try{"
    'var m=window.localStorage.getItem("otzar-color-mode");'
    'if(m==="dark"||m==="light"){'
    'document.documentElement.setAttribute("data-mode",m);'
    "}else{"
    'document.documentElement.removeAttribute("data-mode");'
    "}}catch(e){}})();</script>"
)

# Pre-paint ground. The two hex values are the theme's --ground token
# (theme/otzar.css: light "Oak & Cream" #FAF4E3, dark "Lamplight"
# #201507), keyed exactly as the theme keys them — an explicit
# [data-mode="dark"] always wins, [data-mode="light"] opts out of the
# OS-preference rule. Keep in step with otzar.css's token blocks.
_GROUND_STYLE = (
    "<style>"
    "html{background:#FAF4E3}"
    'html[data-mode="dark"]{background:#201507}'
    "@media (prefers-color-scheme:dark){"
    'html:not([data-mode="light"]){background:#201507}}'
    "</style>"
)
_LINK_TEMPLATE = '<link rel="stylesheet" href="{}?v=' + _LOADER_VERSION + '">'
_SCRIPT_TEMPLATE = '<script src="{}?v=' + _LOADER_VERSION + '" defer></script>'
_HEAD_OPEN_RE = re.compile(rb"<head[^>]*>", re.IGNORECASE)
_EXCLUDED_PREFIXES = ("/api/", "/static/", "/admin/")


class OtzarThemeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/":
            # The root path is this package's home page; see the
            # header note on why the claim is made here and not in
            # the URLconf.
            response = otzar_views.home_page(request)
        else:
            response = self.get_response(request)
        self._inject(request, response)
        return response

    def _inject(self, request, response):
        if response.status_code != 200:
            return
        if request.path.startswith(_EXCLUDED_PREFIXES):
            return
        content_type = response.get("Content-Type", "")
        if "text/html" not in content_type:
            return
        if getattr(response, "streaming", False) or not hasattr(response, "content"):
            return
        body = response.content
        if b"load-otzar-css.js" in body or b"</head>" not in body:
            return
        link = _LINK_TEMPLATE.format(
            staticfiles_storage.url("otzar/otzar.css")
        ).encode()
        script = _SCRIPT_TEMPLATE.format(
            staticfiles_storage.url("otzar/load-otzar-css.js")
        ).encode()
        pdf_script = _SCRIPT_TEMPLATE.format(
            staticfiles_storage.url("otzar/pdf-link.js")
        ).encode()
        body = body.replace(b"</head>", link + script + pdf_script + b"</head>", 1)
        match = _HEAD_OPEN_RE.search(body)
        if match:
            ground = _MODE_SCRIPT.encode() + _GROUND_STYLE.encode()
            body = body[: match.end()] + ground + body[match.end():]
        response.content = body
        if response.has_header("Content-Length"):
            del response["Content-Length"]

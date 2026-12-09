# OpenSefer page titles — brand suffixes for reader.views.get_page_title.
#
# Written against upstream pin a21795433acda757f7c5f4bb973532f3303f876a
# (see ../../PIN). Upstream's files are never modified.
#
# Where the "Sefaria" in the tab title comes from: reader/views.py's
# get_page_title() builds every reader page title as
# "<base> | <suffix>" from a suffix table hardcoded in that function —
# for the library module: "Sefaria Library" (default), "Texts from the
# Sefaria Library" (topic pages), and "Sefaria: a Living Library of
# Jewish Texts Online" (home, where the suffix is the whole title).
# Unlike the format string, the suffixes are NOT gettext-wrapped in
# the composed form — one exception: with an empty base title the
# function returns _(suffix), so the whole title there passes
# through Django's catalogs (that is how the Hebrew home title was
# localized). That sub-case is covered upstream-style by this
# package's own locale catalogs (locale/{en,he}, wired through
# LOCALE_PATHS in deploy/local_settings.py); this wrapper covers
# the composed forms and backstops the English whole titles. No
# SITE_SETTINGS key reaches the suffixes (the client side has the
# same table in JS — sefaria.js's getPageTitle — but there the
# default suffix is the settings-driven 'common.library_name',
# already ours; the two remaining JS keys are re-pointed in
# ../../overrides/strings.js). The Django-side table has exactly
# one consumer surface: calls to get_page_title itself.
#
# What this module does: install() wraps that one function. The
# wrapper calls the original and rewrites ONLY a trailing library
# suffix (or the whole string, for the home title) to the Otzar
# equivalents:
#
#   "Sefaria: a Living Library of Jewish Texts Online" -> "OpenSefer"
#   "Texts from the Sefaria Library"                   -> "Texts from OpenSefer"
#   "Sefaria Library"                                  -> "OpenSefer"
#
# The home title drops Sefaria's tagline rather than adopting it: the
# tagline is Sefaria's brand line, not a description of this library,
# and the plain library name is the same string the per-page suffix
# already carries ("<Text> | OpenSefer", from LIBRARY_NAME).
# Base titles are never touched — a text whose own name contains one
# of these phrases mid-string is unaffected, because the mapping is
# anchored to the end of the composed title (or an exact whole-string
# match). Voices-module titles are left alone: the module is selected
# by hostname (sefaria/system/middleware.py), this deployment serves
# the library module on its only hostname, and "Voices on Sefaria"
# names a product this site does not run.
#
# Why a wrapper in the site package: it is the narrowest lane that
# reaches a hardcoded Python literal — the same shape as the webpack
# wrappers in ../../overrides/ (wrap the upstream unit, change the
# minimum, leave the original importable). install() runs from this
# package's urls.py, which Django imports while building the URLconf,
# before any request is served. Two modules hold the function:
# reader.views (its own views call the module global) and
# sourcesheets.views (which imported the name directly, so its
# binding is re-pointed too — but only if it still binds the same
# original function object).
#
# Pin-upgrade checklist: re-grep "from reader.views import" for new
# direct importers of get_page_title; re-check the three suffix
# literals in reader/views.py; if upstream ever drives the suffixes
# from SITE_SETTINGS or gettext, delete this module and use that.
import reader.views as _reader_views

_SUFFIX_MAP = (
    ("Sefaria: a Living Library of Jewish Texts Online", "OpenSefer"),
    ("Texts from the Sefaria Library", "Texts from OpenSefer"),
    ("Sefaria Library", "OpenSefer"),
)


def _map_title(result, module):
    if module != "library" or not isinstance(result, str):
        return result
    for old, new in _SUFFIX_MAP:
        if result == old:
            return new
        tail = " | " + old
        if result.endswith(tail):
            return result[: -len(tail)] + " | " + new
    return result


def install():
    original = _reader_views.get_page_title
    if getattr(original, "_otzar_title_wrapper", False):
        return

    def get_page_title(base_title, module, page_type=""):
        return _map_title(original(base_title, module, page_type), module)

    get_page_title._otzar_title_wrapper = True
    _reader_views.get_page_title = get_page_title

    # sourcesheets.views imported the function by name; re-point its
    # binding, but only while it still binds the same original.
    try:
        import sourcesheets.views as _sourcesheets_views
    except Exception:
        return
    if getattr(_sourcesheets_views, "get_page_title", None) is original:
        _sourcesheets_views.get_page_title = get_page_title

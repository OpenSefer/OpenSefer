# OpenSefer site settings.
# Upstream loads this module via SITE_PACKAGE in local_settings.py.
# The key set mirrors upstream sites/s4d/site_settings.py at the pinned
# commit (see ../../PIN): s4d is upstream's other non-Sefaria library, and
# its settings carry every key upstream code reads directly (an earlier
# draft modelled on sites/generic omitted COLLECTIONS_BUCKET /
# PROFILES_BUCKET / UGC_BUCKET / TOPICS_BUCKET, and the app refuses to
# boot without them — verified live 2026-11-11). Bucket names follow
# s4d's pattern; they only matter if uploads are enabled.
#
# One deliberate difference from s4d: TORAH_SPECIFIC is True (the user's
# direction, 2026-11-11 — "we are torah specific"). At this pin the flag
# also gates two upstream behaviours: the reader's display-options menu
# crashes on first render for TORAH_SPECIFIC=False sites (an upstream
# null deref that Sefaria.org never hits because the flag short-circuits
# it), and get_all_calendar_items() returns [] for non-Torah sites,
# which starves the stock library page's learning-schedules sidebar.
SITE_SETTINGS = {
    "TORAH_SPECIFIC": True,
    # Calendar modules disabled on this site (names from
    # sefaria.utils.calendars.CALENDAR_MODULES). These have no schedule
    # data here and/or point at works this library does not host, so
    # they only produced empty items and per-request log errors
    # (2026-12-15). Disabled modules are not called at all. To
    # re-enable one when its text/data lands, remove its name here.
    # Enabled: parashat_hashavua_and_haftara, daily_929, tanakh_yomi.
    "DISABLED_CALENDAR_ITEMS": [
        "daf_yomi",
        "daily_mishnayot",
        "daily_rambam",
        "daily_rambam_three",
        "daf_weekly",
        "halakhah_yomit",
        "arukh_hashulchan",
        "tikkunei_yomi",
        "hok_leyisrael",
        "tanya_yomi",
        "yerushalmi_yomi",
    ],
    "LIBRARY_ASSISTANT_ENABLED": False,
    "SITE_NAME": {"en": "OpenSefer", "he": "OpenSefer"},
    "LIBRARY_NAME": {
        "en": "OpenSefer",
        "he": "OpenSefer",
    },
    "SUPPORTED_TRANSLATION_LANGUAGES": ["en"],
    # Header.jsx reads _siteSettings.HELP_CENTER_URLS unconditionally
    # (sites/sefaria defines it; sites/generic and sites/s4d omit it and
    # the client app crashes without it at this pin — verified live
    # 2026-11-11). Values are Sefaria's own help center, which documents
    # the reader this site runs; Otzar has no help center of its own.
    "HELP_CENTER_URLS": {
        "EN_US": "https://help.sefaria.org/hc/en-us",
        "HE": "https://help.sefaria.org/hc/he",
        "GETTING_STARTED": "https://help.sefaria.org/hc/en-us/articles/21471911125020-Video-Guide-How-to-Get-Started-Navigating-the-Library",
        "TRANSLATION_PREFERENCE_EN": "https://help.sefaria.org/hc/en-us/articles/18613593620636-How-to-Choose-a-Preferred-Translation",
        "TRANSLATION_PREFERENCE_HE": "https://help.sefaria.org/hc/he/articles/18613593620636-%D7%91%D7%97%D7%99%D7%A8%D7%AA-%D7%AA%D7%A8%D7%92%D7%95%D7%9D-%D7%9E%D7%95%D7%A2%D7%93%D7%A3",
    },
    "LIBRARY_MESSAGE": {
        "en": "OpenSefer publishes classical Hebrew works in a new English translation, segment by segment, Hebrew and English side by side.",
        "he": "OpenSefer מפרסמת ספרי קודש קלאסיים בתרגום אנגלי חדש, קטע אחר קטע, העברית והאנגלית זו לצד זו.",
    },
    "COLLECTIONS_BUCKET": "otzar-collection-images",
    "PROFILES_BUCKET": "otzar-profile-pictures",
    "UGC_BUCKET": "otzar-sheet-user-uploaded-media",
    "TOPICS_BUCKET": "topicimages",
}

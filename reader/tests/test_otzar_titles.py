import json
from pathlib import Path

import pytest
from django.test import override_settings
from django.utils.translation import override

from reader import views
from sites.otzar.site_settings import SITE_SETTINGS

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(("lang", "title"), [("en", "Prayer"), ("he", "תפילה")])
@override_settings(LOCALE_PATHS=[ROOT / "sites/otzar/locale", ROOT / "locale"])
def test_topic_titles_match_reader(monkeypatch, lang, title):
    monkeypatch.setattr(views, "SITE_SETTINGS", SITE_SETTINGS)
    messages = json.loads((ROOT / f"static/js/sefaria/i18n/interface/{lang}.json").read_text(encoding="utf-8"))
    suffix = messages["sefaria.texts_from_the_sefaria_library"]
    with override(lang):
        assert views.get_page_title(title, "library", views.PageTypes.TOPIC) == f"{title} | {suffix}"
        assert views.get_page_title("", "library", views.PageTypes.TOPIC) == suffix
        assert views.get_page_title("", "library", views.PageTypes.HOME) == "OpenSefer"

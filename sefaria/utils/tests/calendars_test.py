from datetime import date

import sefaria.utils.calendars as c
from sefaria.system.database import db


def setup_module(module):
    db.dafyomi.insert_many(
        [
            {"date": "1/1/1100", "daf": "Berakhot 2"},
            {"date": "1/2/1100", "daf": "Berakhot 3", "displayValue": {"en": "Funny Name!", "he": "משהו מצחיק"}},
        ]
    )


def teardown_module():
    db.dafyomi.delete_one({"date": "1/1/1100"})
    db.dafyomi.delete_one({"date": "1/2/1100"})


class Test_daf_yomi:
    def test_simple(self):
        df = c.daf_yomi(date(1100, 1, 1))[0]
        keys = ["title", "displayValue", "url", "ref", "order", "category"]
        assert all(k in df for k in keys)
        assert df["title"]["en"] == "Daf Yomi"
        assert df["title"]["he"] == "דף יומי"
        assert df["displayValue"]["en"] == "Berakhot 2"
        assert df["displayValue"]["he"] == "ברכות ב׳"
        assert df["ref"] == "Berakhot 2"
        assert df["url"] == "Berakhot.2"
        assert df["order"] == 3
        assert df["category"] == "Talmud"

    def test_special_display(self):
        df = c.daf_yomi(date(1100, 1, 2))[0]
        assert df["ref"] == "Berakhot 3"
        assert df["displayValue"]["en"] == "Funny Name!"
        assert df["displayValue"]["he"] == "משהו מצחיק"
        assert df["url"] == "Berakhot.3"


class Test_this_weeks_parasha:
    pass
    # c.this_weeks_parasha()


class Test_disabled_calendar_items:
    def test_disabled_modules_are_skipped(self, monkeypatch):
        """Modules named in DISABLED_CALENDAR_ITEMS must not be called."""
        called = []

        def fake(name):
            def module(datetime_obj, diaspora=True, custom=None):
                called.append(name)
                return [{"title": {"en": name}}]
            return module

        monkeypatch.setattr(
            c, "CALENDAR_MODULES",
            (("kept_module", fake("kept_module")),
             ("disabled_module", fake("disabled_module"))),
        )
        monkeypatch.setitem(c.SITE_SETTINGS, "TORAH_SPECIFIC", True)
        monkeypatch.setitem(
            c.SITE_SETTINGS, "DISABLED_CALENDAR_ITEMS", ["disabled_module"]
        )
        items = c.get_all_calendar_items(date(2026, 12, 15))
        assert called == ["kept_module"]
        assert [item["title"]["en"] for item in items] == ["kept_module"]

    def test_no_disabled_setting_calls_everything(self, monkeypatch):
        called = []

        def module(datetime_obj, diaspora=True, custom=None):
            called.append(True)
            return []

        monkeypatch.setattr(c, "CALENDAR_MODULES", (("only_module", module),))
        monkeypatch.setitem(c.SITE_SETTINGS, "TORAH_SPECIFIC", True)
        monkeypatch.delitem(
            c.SITE_SETTINGS, "DISABLED_CALENDAR_ITEMS", raising=False
        )
        assert c.get_all_calendar_items(date(2026, 12, 15)) == []
        assert called == [True]

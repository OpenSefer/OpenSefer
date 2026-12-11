from author_name_normalization import normalize_author_name


def test_prefixes_plain_names():
    assert normalize_author_name("Shimshon ben Tzadok") == "R. Shimshon ben Tzadok"
    assert normalize_author_name("Isaac Campanton") == "R. Isaac Campanton"
    assert normalize_author_name(
        "Chaim ben Betzalel (the Maharal's brother), of Friedberg"
    ) == "R. Chaim ben Betzalel (the Maharal's brother), of Friedberg"
    assert normalize_author_name(
        "Moshe ben Nachman (the Ramban)"
    ) == "R. Moshe ben Nachman (the Ramban)"


def test_leaves_honorific_forms():
    for name in [
        "R. Yosef Karo",
        "Rebbe Nachman of Breslov",
        "Rabbenu Tam",
        "Rabbeinu Nissim of Gerona (the Ran)",
        "The Maharal of Prague (R. Yehudah Loew)",
        "Maharal of Prague (R. Yehudah Loew)",
        "the Ramban (R. Moshe ben Nachman)",
        "Rabbeinu Yonah Gerondi (attributed)",
        "Anonymous",
        "R. Yisrael Meir Kagan, the Chafetz Chaim",
    ]:
        assert normalize_author_name(name) == name


def test_opt_out_and_idempotent():
    assert normalize_author_name("Isaac Campanton", not_rabbi=True) == "Isaac Campanton"
    once = normalize_author_name("Shimshon ben Tzadok")
    assert normalize_author_name(once) == once
    assert normalize_author_name("") == ""

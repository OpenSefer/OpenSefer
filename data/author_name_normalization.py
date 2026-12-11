"""Author display-name normalization for OpenSefer author topics.

Rabbinic authors carry the "R. " prefix in their English primary
title. There is no reliable rabbi flag in the book metadata, and
the OpenSefer catalog is rabbinic, so normalization applies by
default in the loader path that creates author topics; a metadata
file opts out with "author_not_rabbi": true. The rule is
conservative and idempotent: only a leading honorific exempts a
name (R. / Rabbi / Rabbeinu / Rabbenu / Rebbe / Rav, an established
leading epithet such as "The Maharal of Prague (R. Yehudah Loew)",
"Maharal of Prague ...", or "the Ramban (R. Moshe ben Nachman)",
or "Anonymous"). A name starting with a plain personal name gets
the prefix even when it carries a parenthetical epithet, e.g.
"Moshe ben Nachman (the Ramban)" becomes
"R. Moshe ben Nachman (the Ramban)".
"""

import re

_LEADING_HONORIFIC_RE = re.compile(
    r"^(R\.\s|Rabbi\b|Rabbeinu\b|Rabbenu\b|Rebbe\b|Rav\b|Anonymous\b"
    r"|Maharal\b"
    r"|The (Maharal|Ramban|Ran|Netziv|Chafetz Chaim)\b"
    r"|the (Ramban|Ran|Netziv|Chafetz Chaim)\b)",
    re.IGNORECASE)


def normalize_author_name(name, *, not_rabbi=False):
    name = (name or "").strip()
    if not name or not_rabbi or _LEADING_HONORIFIC_RE.match(name):
        return name
    return f"R. {name}"

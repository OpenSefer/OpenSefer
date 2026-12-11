"""Author display-name normalization for OpenSefer author topics.

Rabbinic authors carry the "R. " prefix in their English primary
title. There is no reliable rabbi flag in the book metadata, and
the OpenSefer catalog is rabbinic, so normalization applies by
default in the loader path that creates author topics; a metadata
file opts out with "author_not_rabbi": true. The rule is
conservative and idempotent: names already carrying an honorific
(R. / Rabbi / Rabbeinu / Rav, or an established form containing
one, e.g. "The Maharal of Prague (R. Yehudah Loew)" or
"Moshe ben Nachman (the Ramban)") are left unchanged.
"""

import re

_HONORIFIC_RE = re.compile(
    r"^(R\.\s|Rabbi\b|Rabb?(?:ei|e)nu\b|Rebbe?\b|Rav\b|The (Maharal|Ramban|Ran|Netziv|Chafetz Chaim)\b)"
    r"|\(R\.\s|\(the (Ramban|Ran|Netziv|Chafetz Chaim)\)",
    re.IGNORECASE)


def normalize_author_name(name, *, not_rabbi=False):
    name = (name or "").strip()
    if not name or not_rabbi or _HONORIFIC_RE.search(name):
        return name
    return f"R. {name}"

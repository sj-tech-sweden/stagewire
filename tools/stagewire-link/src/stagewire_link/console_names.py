"""Make a channel name acceptable to the console before it is sent.

Mixing Station validates names per console and says so in the parameter definition
(``GET /console/data/definitions2/ch.N.cfg.name`` -> ``constraints: ["ASCII text", "Max length 8"]``
on Mixing Station's GLD model). A name that breaks them is rejected with HTTP 400, so a Swedish name or a long
channel-list name never reached the strip. Fitting it instead keeps the strip useful: "Björn"
becomes "Bjorn", "Voc Drums" becomes "Voc Drum".
"""

from __future__ import annotations

import re
import unicodedata

_MAX = re.compile(r"max(?:imum)?\s+length\s+(\d+)", re.IGNORECASE)

# NFKD does not decompose these, so they would otherwise be dropped as non-ASCII.
_EXTRA = str.maketrans({"ø": "o", "Ø": "O", "æ": "ae", "Æ": "AE", "ß": "ss", "đ": "d", "ł": "l"})


def parse_constraints(constraints: list | None) -> tuple[int | None, bool]:
    """``(max length or None, ascii only)`` from a definition's ``constraints`` strings."""
    max_len: int | None = None
    ascii_only = False
    for text in constraints or []:
        text = str(text)
        if "ascii" in text.lower():
            ascii_only = True
        match = _MAX.search(text)
        if match:
            max_len = int(match.group(1))
    return max_len, ascii_only


def fit_name(name: str, max_len: int | None, ascii_only: bool) -> str:
    """Transliterate to ASCII (å→a, ö→o) when required, then cut to ``max_len``.

    May return ``""`` when nothing survives (a name in Cyrillic or CJK on an ASCII-only console);
    callers must skip the write instead of blanking the strip.
    """
    if ascii_only:
        folded = unicodedata.normalize("NFKD", name.translate(_EXTRA))
        name = "".join(ch for ch in folded if ord(ch) < 128 and not unicodedata.combining(ch))
    name = name.strip()
    if max_len is not None:
        name = name[:max_len].rstrip()
    return name

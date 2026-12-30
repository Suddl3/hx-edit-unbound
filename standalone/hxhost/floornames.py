"""Names as the Floor and HX Edit have them: printable ASCII. One rule for presets, setlists, favourites and IRs that come in from files."""
from __future__ import annotations

import unicodedata

# Letters and signs that Unicode does not take apart
FOR = str.maketrans({"\u00df": "ss", "\u1e9e": "SS", "\u00e6": "ae", "\u00c6": "AE", "\u0153": "oe", "\u0152": "OE", "\u00f8": "o", "\u00d8": "O",
                     "\u0142": "l", "\u0141": "L", "\u0111": "d", "\u0110": "D", "\u00f0": "d", "\u00d0": "D", "\u00fe": "th", "\u00de": "Th",
                     "\u0131": "i", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2212": "-",
                     "\u00d7": "x", "\u00b7": ".", "\u2122": None, "\u00ae": None, "\u00a9": None})


def floor_name(text: str) -> str:
    """text with each letter without its accent, and "?" for what has no such form."""
    parts = unicodedata.normalize("NFKD", unicodedata.normalize("NFC", text).translate(FOR))
    return "".join(c if " " <= c <= "~" else "?" for c in parts if not unicodedata.combining(c))

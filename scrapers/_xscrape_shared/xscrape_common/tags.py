# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared tag-name normalisation for Stash script scrapers.

Stash tag names should be whitespace-normalised, title-cased and deduplicated
case-insensitively. Common industry acronyms and deliberate mixed-case names
(``HD``, ``POV``, ``OnlyFans``) are preserved, numeric ranges such as ``18-25``
are kept, and word hyphens become spaces (``blow-job`` -> ``Blow Job``).
"""

from __future__ import annotations

import re
from typing import Any, Iterable, List

ACRONYM_TAGS = {
    "a2m", "atm", "bbc", "bbg", "bbw", "bdsm", "bgg", "bj", "bts", "bwc", "cd",
    "cfnm", "cmnf", "dilf", "dp", "dvp", "ffm", "fmm", "gfe", "ggg", "gilf",
    "hd", "hq", "milf", "mmf", "pov", "pse", "ts", "tsr", "uhd", "vr", "4k",
    "8k", "60fps",
}

# Acronyms that also stay uppercase when glued to another word, for example
# ``bbcs`` -> ``BBCs`` or ``bbcslut`` -> ``BBCslut``. Kept deliberately small:
# matching short acronyms inside words would corrupt ordinary words (``pov``
# would turn ``poverty`` into ``POVerty``).
EMBEDDED_ACRONYM_TAGS = ("bbc", "mmf", "ffm")


def _cap_tag_word(word: str) -> str:
    if not word:
        return word
    match = re.fullmatch(r"\(([^)]*)\)", word)
    if match:
        return "(" + _cap_tag_word(match.group(1)) + ")"
    key = word.casefold()
    if key in ACRONYM_TAGS:
        return word.upper()
    # Keep deliberate mixed casing such as 60FPS, 4K or FMM; otherwise
    # title-case the word, then restore embedded acronym runs (``bbcs`` ->
    # ``BBCs``, ``CheatingWithBbc`` -> ``CheatingWithBBC``).
    if not re.search(r"[A-Z]", word[1:]) and not (
            re.search(r"\d", word) and re.search(r"[A-Z]", word)):
        word = word[:1].upper() + word[1:].lower()
    for acronym in EMBEDDED_ACRONYM_TAGS:
        if acronym in word.casefold():
            word = re.sub(acronym, acronym.upper(), word, flags=re.IGNORECASE)
    return word


# Camel-case compounds such as ``GroupSex`` or ``HighDefinition`` read better
# as separate words. Splitting is opt-in per site: other sites use deliberate
# mixed-case tag names (``CumSwap``, ``OnlyFans``) that must stay intact.
_COMPOUND_BOUNDARY_RE = re.compile(r"(?<=[A-Za-z])(?=[A-Z][a-z])")


def split_compound_tag_name(value: str) -> str:
    """Split camel-case compounds into words (``GroupSex`` -> ``Group Sex``)."""
    return _COMPOUND_BOUNDARY_RE.sub(" ", str(value or ""))


def normalise_tag_name(value: str) -> str:
    """Normalise a tag name and title-case it for Stash.

    Collapses whitespace and underscores, keeps numeric ranges such as
    ``18-25``, turns word hyphens into spaces (``blow-job`` -> ``Blow Job``),
    preserves acronyms and deliberate mixed casing (``HD``, ``DP``, ``60FPS``),
    and title-cases every other word.
    """
    text = " ".join(str(value or "").replace("_", " ").split())
    words = []
    for word in text.split():
        if "-" in word and not re.search(r"\d", word):
            parts = [part for part in word.split("-") if part]
            words.append(" ".join(_cap_tag_word(part) for part in parts))
            continue
        words.append(_cap_tag_word(word))
    return " ".join(words)


def dedupe_names(values: Iterable[str]) -> List[str]:
    """Normalise and case-insensitively deduplicate a sequence of names."""
    seen = set()
    result = []
    for value in values:
        text = normalise_tag_name(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def normalise_tag_list(tags: Iterable[Any]) -> List[dict]:
    """Return Stash ``ScrapedTag`` dictionaries with normalised, unique names.

    Accepts either tag dictionaries or plain strings, strips unsupported
    ``url``/``urls`` keys, and drops empty or duplicate names.
    """
    seen = set()
    result: List[dict] = []
    for tag in tags or []:
        if isinstance(tag, dict):
            if "name" not in tag:
                continue
            cleaned = {key: value for key, value in tag.items()
                       if key not in ("url", "urls")}
            name = normalise_tag_name(str(cleaned.get("name") or ""))
            if not name:
                continue
            cleaned["name"] = name
        elif isinstance(tag, str):
            name = normalise_tag_name(tag)
            if not name:
                continue
            cleaned = {"name": name}
        else:
            continue

        key = cleaned["name"].casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(cleaned)
    return result

# SPDX-License-Identifier: AGPL-3.0-or-later
"""Shared performer-name normalisation for xscrape scrapers.

Performer names arrive with inconsistent separators and CamelCase joining.
Names should be whitespace-normalised, hyphens and underscores become spaces,
CamelCase words are split, and duplicate/redundant entries are removed before
the fragment is returned to Stash.
"""

from __future__ import annotations

import html
import re
from typing import Iterable, List

_SEPARATORS_RE = re.compile(r"[-_]+")
_LOWER_UPPER_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_ACRONYM_UPPER_RE = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])")


def normalise_performer_name(value: object) -> str:
    """Convert a raw performer name to a clean display name.

    ``Harley-Brown`` and ``Harley_Brown`` become ``Harley Brown``,
    ``HarleyBrown`` becomes ``Harley Brown``, and an existing ``Jordi ENP`` is
    left intact.
    """
    text = html.unescape(str(value or ""))
    text = _SEPARATORS_RE.sub(" ", text)
    text = _LOWER_UPPER_RE.sub(" ", text)
    text = _ACRONYM_UPPER_RE.sub(" ", text)
    return " ".join(text.split())


def dedupe_performer_names(values: Iterable[object]) -> List[str]:
    """Normalise performer names and deduplicate them case-insensitively."""
    seen = set()
    result: List[str] = []
    for value in values:
        name = normalise_performer_name(value)
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            result.append(name)
    return result


def sanitise_performer_names(values: Iterable[object]) -> List[str]:
    """Normalise names and drop single-word fragments of multi-word names.

    If ``Harley Brown`` is present alongside both ``Harley`` and ``Brown``,
    the two single-word entries are redundant and removed.  A single-word name
    is only removed when every word of a multi-word name also appears on its
    own, so an unrelated standalone name is not dropped.
    """
    names = dedupe_performer_names(values)
    single_words = {
        name.casefold()
        for name in names
        if len(name.split()) == 1
    }
    redundant = set()
    for name in names:
        words = [word.casefold() for word in name.split()]
        if len(words) > 1 and all(word in single_words for word in words):
            redundant.update(words)
    return [name for name in names if name.casefold() not in redundant]

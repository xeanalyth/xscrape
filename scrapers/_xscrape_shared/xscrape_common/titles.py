# SPDX-License-Identifier: AGPL-3.0-or-later
"""Title matching for Stash name and fragment lookups.

Sites usually return a relevance-ordered list of search hits, but relevance is
not the same as the title Stash asked for. A plain "exact, then prefix, then
first result" picker returns an unrelated scene whenever the query is a
middle-of-title fragment, because no candidate satisfies the first two rules.
The helpers here score every candidate instead:

* an exact title wins;
* a title that starts with the query (or the query with the title) ranks next;
* otherwise the share of wanted words a candidate contains decides, with a
  small precision term that prefers the shortest candidate when coverage ties.

Candidates below :data:`TITLE_MATCH_THRESHOLD` are ignored, so a search that
returns only loosely related scenes yields ``None`` (an empty Stash result)
rather than the wrong scene.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Callable, Dict, Iterable, Optional, Sequence

#: Candidates scoring below this are treated as no match.
TITLE_MATCH_THRESHOLD = 0.7

_EXACT = 1.0
_PREFIX = 0.95
_COVERAGE_WEIGHT = 0.9
_PRECISION_WEIGHT = 0.1

_PUNCTUATION_RE = re.compile(r"[^\w\s]+", re.UNICODE)


def normalise_title(value: Any) -> str:
    """Default normalisation: case, ampersands, accents and punctuation."""
    text = str(value or "").casefold().replace("&", " and ")
    text = "".join(
        char for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char))
    text = _PUNCTUATION_RE.sub(" ", text)
    return " ".join(text.split())


def title_match_score(
        candidate: Any, wanted: Any,
        normalise: Callable[[Any], str] = normalise_title) -> float:
    """Return how well ``candidate`` matches ``wanted``, in ``0.0``-``1.0``."""
    return _score_normalised(normalise(candidate), normalise(wanted))


def _score_normalised(candidate: str, wanted: str) -> float:
    if not candidate or not wanted:
        return 0.0
    candidate_tokens = candidate.split()
    wanted_tokens = wanted.split()
    if candidate_tokens == wanted_tokens:
        return _EXACT
    if candidate_tokens[:len(wanted_tokens)] == wanted_tokens or \
            wanted_tokens[:len(candidate_tokens)] == candidate_tokens:
        return _PREFIX
    wanted_words = set(wanted_tokens)
    candidate_words = set(candidate_tokens)
    overlap = wanted_words & candidate_words
    if not overlap:
        return 0.0
    coverage = len(overlap) / len(wanted_words)
    precision = len(overlap) / len(candidate_words)
    return coverage * _COVERAGE_WEIGHT + precision * _PRECISION_WEIGHT


def pick_best(
        items: Iterable[Dict[str, Any]],
        title: Any,
        *,
        normalise: Callable[[Any], str] = normalise_title,
        keys: Sequence[str] = ("title", "name"),
        threshold: float = TITLE_MATCH_THRESHOLD) -> Optional[Dict[str, Any]]:
    """Pick the search result whose title best matches ``title``.

    ``normalise`` lets a package reuse its own title cleaning (site branding,
    downloader suffixes and so on); both the wanted title and each candidate
    are normalised through it. ``keys`` lists the candidate fields to try, in
    order. When several candidates tie, the first one wins. Returns ``None``
    when no candidate reaches ``threshold``; an empty ``title`` keeps the old
    "first result" behaviour.
    """
    candidates = [item for item in items if isinstance(item, dict)]
    if not candidates:
        return None
    wanted = normalise(title)
    if not wanted:
        return candidates[0]

    best: Optional[Dict[str, Any]] = None
    best_score = 0.0
    for item in candidates:
        candidate = _item_title(item, keys)
        if not candidate:
            continue
        score = _score_normalised(normalise(candidate), wanted)
        if score > best_score:
            best, best_score = item, score
    if best is None or best_score < threshold:
        return None
    return best


def _item_title(item: Dict[str, Any], keys: Sequence[str]) -> str:
    for key in keys:
        value = item.get(key)
        if value:
            return str(value)
    return ""

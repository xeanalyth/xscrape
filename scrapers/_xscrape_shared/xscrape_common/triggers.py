# SPDX-License-Identifier: AGPL-3.0-or-later
"""Default filename trigger words for keyword-triggered scraping.

Scrape Orchestrator's Keyword Triggers pair a scraper with whole words or
phrases found in a scene path.  Packages can advertise a sensible default set
through a module-level ``trigger_words()`` function and the
``--trigger-words`` CLI option handled here, so Orchestrator can discover the
list without importing the scraper module.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable, Iterable, List, Optional, Sequence


def normalise_trigger_words(words: Optional[Iterable[Any]]) -> List[str]:
    """Return trimmed, non-empty, case-insensitively unique trigger words."""
    result: List[str] = []
    seen = set()
    for value in words or ():
        text = " ".join(str(value or "").split())
        key = text.casefold()
        if not text or key in seen:
            continue
        seen.add(key)
        result.append(text)
    return result


def run_trigger_words_cli(
    argv: Optional[Sequence[str]] = None,
    provider: Optional[Callable[[], Iterable[Any]]] = None,
    *,
    fallback_words: Optional[Iterable[Any]] = None,
) -> Optional[int]:
    """Handle ``--trigger-words`` and return None for normal CLI runs.

    Site scripts call this before their regular argument parser, like
    :func:`xscrape_common.index.run_index_cli`, so the option works alongside
    ``--stash`` and subcommands without changing those parsers.  The command
    prints a JSON array of trigger words and never touches the network or
    reads Stash's stdin.
    """
    arguments = list(sys.argv[1:] if argv is None else argv)
    if "--trigger-words" not in arguments:
        return None
    try:
        raw = provider() if provider is not None else fallback_words
        words = normalise_trigger_words(raw)
    except Exception as exc:  # noqa: BLE001 - report provider failures plainly
        print(f"error: could not read trigger words: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(words, ensure_ascii=False))
    return 0

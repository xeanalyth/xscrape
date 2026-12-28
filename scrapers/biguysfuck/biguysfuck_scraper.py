#!/usr/bin/env python3
"""Stash script scraper for biguysfuck.com (HotGuysFuck network).

The shared ``hgf_network_scraper`` runtime handles the catalogue API, scene
pages and model pages.  This entry point fixes the site so Stash YAML and the
``--index`` CLI do not need to pass ``--site``.
"""

import sys
from pathlib import Path
from typing import List, Optional, Sequence

_shared = Path(__file__).resolve().parents[1] / "_xscrape_shared"
if str(_shared) not in sys.path:
    sys.path.insert(0, str(_shared))

from hgf_network_scraper import main as _network_main
from xscrape_common.triggers import run_trigger_words_cli

TRIGGER_WORDS = (
    "BiGuysFuck",
    "Bi Guys Fuck",
)


def trigger_words() -> List[str]:
    """Return default filename trigger words for Scrape Orchestrator."""
    return list(TRIGGER_WORDS)


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    trigger_result = run_trigger_words_cli(arguments, trigger_words)
    if trigger_result is not None:
        return trigger_result
    return _network_main(["--site", "biguysfuck", *arguments])


if __name__ == "__main__":
    raise SystemExit(main())

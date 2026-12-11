#!/usr/bin/env python3
"""Stash script scraper for sugardaddyporn.com (HotGuysFuck network).

The shared ``hgf_network_scraper`` runtime handles the catalogue API, scene
pages and model pages.  This entry point fixes the site so Stash YAML and the
``--index`` CLI do not need to pass ``--site``.
"""

import sys
from pathlib import Path

_shared = Path(__file__).resolve().parents[1] / "_xscrape_shared"
if str(_shared) not in sys.path:
    sys.path.insert(0, str(_shared))

from hgf_network_scraper import main as _network_main


if __name__ == "__main__":
    raise SystemExit(_network_main(["--site", "sugardaddyporn", *sys.argv[1:]]))

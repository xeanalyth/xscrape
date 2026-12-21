#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for TeenPorn24 (xscrape KVS family)."""

import sys
from pathlib import Path

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _family = _base / "_xscrape_kvs"
    if _family.is_dir():
        sys.path.insert(0, str(_family))
        break

from kvs_scraper import main_for


if __name__ == "__main__":
    sys.exit(main_for("teenporn24", package_dir=Path(__file__).resolve().parent))

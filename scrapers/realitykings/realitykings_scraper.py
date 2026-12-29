#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Reality Kings (xscrape Aylo family)."""

import sys
from pathlib import Path
from typing import Optional, Sequence

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _family = _base / "_xscrape_aylo"
    if _family.is_dir():
        sys.path.insert(0, str(_family))
        break

from xscrape_aylo import main_for


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    return main_for("realitykings", arguments)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Reality Kings (xscrape Aylo family)."""

import sys
from pathlib import Path
from typing import List, Optional, Sequence

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _family = _base / "_xscrape_aylo"
    if _family.is_dir():
        sys.path.insert(0, str(_family))
        break

from xscrape_aylo import main_for
from xscrape_common.triggers import run_trigger_words_cli

# Official brand plus every network site listed on realitykings.com/sites.
# Both the displayed name and a no-space joined form are included because
# Orchestrator does not split CamelCase when matching filenames.
TRIGGER_WORDS = (
    "RealityKings",
    "Reality Kings",
    "RK Prime",
    "RKPrime",
    "We Live Together",
    "WeLiveTogether",
    "Cum Fiesta",
    "CumFiesta",
    "Crazy College GFs",
    "CrazyCollegeGFs",
    "Look At Her Now",
    "LookAtHerNow",
    "Dare Dorm",
    "DareDorm",
    "Money Talks",
    "MoneyTalks",
    "Moms Lick Teens",
    "MomsLickTeens",
    "Moms Bang Teens",
    "MomsBangTeens",
    "Teens Love Huge Cocks",
    "TeensLoveHugeCocks",
    "Lil Humpers",
    "LilHumpers",
    "Reckless in Miami",
    "RecklessInMiami",
    "Sneaky Sex",
    "SneakySex",
    "In the VIP",
    "InTheVIP",
    "Work Me Harder",
    "WorkMeHarder",
    "Hot Girls Game",
    "HotGirlsGame",
    "Milf Hunter",
    "MilfHunter",
    "Big Naturals",
    "BigNaturals",
    "Monster Curves",
    "MonsterCurves",
    "rks",
    "GF Leaks",
    "GFLeaks",
    "Bad Tow Truck",
    "BadTowTruck",
    "Captain Stabbin",
    "CaptainStabbin",
    "First Time Auditions",
    "FirstTimeAuditions",
)


def trigger_words() -> List[str]:
    """Return default filename trigger words for Scrape Orchestrator."""
    return list(TRIGGER_WORDS)


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    trigger_result = run_trigger_words_cli(arguments, trigger_words)
    if trigger_result is not None:
        return trigger_result
    return main_for("realitykings", arguments)


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for CruisingPorn.

Rewritten from the community YAML scraper as part of the xscrape collection.
The embedded selector definitions drive the shared XPath/JSON runtime in
``xscrape_common.community_scrape``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.community_scrape import run_site_cli
from xscrape_common.stash import normalise_stash_result
from xscrape_common.tags import normalise_tag_list

# --index discovery uses run_index_cli() inside run_site_cli().
SITE = 'cruisingporn'
SPEC = {'name': 'CruisingPorn',
 'actions': {'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['cruisingporn.com/tour/models/'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'performerScraper': {'performer': {'Name': "//div[@class='modelname_new_diane']",
                                                      'Gender': {'fixed': 'Male'},
                                                      'Country': "//span[span[contains(.,'Nationality')]]/span[@class='modelfields_value_new']",
                                                      'Height': {'selector': "//span[span[contains(.,'Height')]]/span[@class='modelfields_value_new']",
                                                                 'postProcess': [{'feetToCm': 'true'}]},
                                                      'PenisLength': {'selector': "//span[span[contains(.,'Cock "
                                                                                  "Size')]]/span[@class='modelfields_value_new']",
                                                                      'postProcess': [{'replace': [{'regex': '([Uu]n)([Cc]ut)',
                                                                                                    'with': ''},
                                                                                                   {'regex': '^',
                                                                                                    'with': "0' "}]},
                                                                                      {'feetToCm': 'true'}]},
                                                      'Circumcised': {'selector': "//span[span[contains(.,'Cock "
                                                                                  "Size')]]/span[@class='modelfields_value_new']",
                                                                      'postProcess': [{'javascript': 'const '
                                                                                                     'm '
                                                                                                     '= '
                                                                                                     '/(Uncut|Cut)/.exec(value);\n'
                                                                                                     'return '
                                                                                                     'm '
                                                                                                     '? '
                                                                                                     'm[1] '
                                                                                                     ': '
                                                                                                     '"";\n'}]},
                                                      'Tags': {'Name': "//span[span[contains(.,'Role')]]/span[@class='modelfields_value_new']"},
                                                      'Details': "//div[@class='about_funfacts']/text()"}}},
 'jsonScrapers': {},
 'driver': {}}


def _stash_result(value: Any) -> Any:
    result = normalise_stash_result(value)
    if isinstance(result, dict) and isinstance(result.get("tags"), list):
        result["tags"] = normalise_tag_list(result["tags"])
    return result


def main(argv: Optional[Sequence[str]] = None) -> int:
    return run_site_cli(SPEC, __file__, normaliser=_stash_result,
                        site=SITE, argv=argv)


if __name__ == "__main__":
    raise SystemExit(main())

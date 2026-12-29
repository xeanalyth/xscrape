#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for LetThemWatch.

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
SITE = 'letthemwatch'
SPEC = {'name': 'LetThemWatch',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['letthemwatch.com',
                                     'cumdumpvan.com',
                                     'hungpapi.com',
                                     'uncutking.com',
                                     'uncutlatinos.com',
                                     'uncuttwinks.com'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'sceneScraper': {'common': {'$info': "//div[@class='memberPicVid']",
                                               '$pic': "//div[@class='player-thumb']//img"},
                                    'scene': {'Title': '$info/h3',
                                              'Date': {'selector': '$info//div[@class="date"]',
                                                       'postProcess': [{'parseDate': 'January 2, '
                                                                                     '2006'}]},
                                              'Details': '$info//div[@class="memberContent"]/p',
                                              'Image': {'selector': '//base/@href | $pic/@src0_1x '
                                                                    '| $pic/@src0_2x | '
                                                                    '$pic/@src_03x | $pic/@src_04x',
                                                        'concat': '__SEP__',
                                                        'postProcess': [{'replace': [{'regex': '^(.+)?__SEP__.+__SEP__(.+)$',
                                                                                      'with': '$1$2'}]}]},
                                              'Studio': {'Name': {'selector': '//meta[@name="author"]/@content',
                                                                  'postProcess': [{'replace': [{'regex': '\\.com$',
                                                                                                'with': ''}]}]}},
                                              'Code': {'selector': "//link[@rel='canonical']/@href",
                                                       'postProcess': [{'replace': [{'regex': '.+/(\\d+).+$',
                                                                                     'with': '$1'}]}]},
                                              'Tags': {'Name': "$info//p[contains(.,'Categories')]/a"},
                                              'Performers': {'Name': "$info//p[contains(.,'Guys')]/a"}}}},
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

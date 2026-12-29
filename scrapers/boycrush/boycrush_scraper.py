#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BoyCrush Network.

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
SITE = 'boycrush'
SPEC = {'name': 'BoyCrush Network',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['tour.boycrush.com/boy-crush-watch-gay-movies/'],
                             'scraper': 'bcScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'bcScraper': {'common': {'$imageUrl': '//div[@class="flv-player-holder"]//video/@poster|//div[@class="flv-player-holder" '
                                                         'and not(//video)]//img/@src'},
                                 'scene': {'Title': {'selector': '//head/title',
                                                     'postProcess': [{'replace': [{'regex': '.* '
                                                                                            'showing '
                                                                                            '(.*) '
                                                                                            'featuring.*',
                                                                                   'with': '$1'}]}]},
                                           'Date': {'selector': '//h2[@class="fsize16"]/text()',
                                                    'postProcess': [{'replace': [{'regex': '(.+) - '
                                                                                           '.*',
                                                                                  'with': '$1'}]},
                                                                    {'parseDate': 'January 2, '
                                                                                  '2006'}]},
                                           'Details': '//div[@class="diary-descr"]',
                                           'Image': '$imageUrl',
                                           'Code': {'selector': '$imageUrl',
                                                    'postProcess': [{'replace': [{'regex': '.*/largethumbs/([^_]+)_.*',
                                                                                  'with': '$1'}]}]},
                                           'Studio': {'Name': {'selector': '$imageUrl',
                                                               'postProcess': [{'replace': [{'regex': '.*/largethumbs/([a-z]+).*',
                                                                                             'with': '$1'}]},
                                                                               {'map': {'bc': 'BoyCrush',
                                                                                        'bt': 'BareTwinks',
                                                                                        'hmt': 'HomeMadeTwinks',
                                                                                        'tast': 'TastyTwink',
                                                                                        'bf': 'BoyFeast'}}]}},
                                           'Performers': {'Name': '//div[@class="models-name"]//h2//a'},
                                           'Tags': {'Name': '//div[@class="models-name"]//h4//a'}}}},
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

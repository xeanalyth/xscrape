#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BBW Highway.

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
SITE = 'bbwhighway'
SPEC = {'name': 'BBW Highway',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['bbwhighway.com/tour/trailers/'],
                             'scraper': 'tour'},
                            {'action': 'scrapeXPath',
                             'url': ['bbwhighway.com/bbwstore/scenes/'],
                             'scraper': 'member'}],
             'sceneByName': {'action': 'scrapeXPath',
                             'queryURL': 'https://bbwhighway.com/bbwstore/search.php?query={}',
                             'scraper': 'search'},
             'sceneByFragment': [],
             'sceneByQueryFragment': {'action': 'scrapeXPath',
                                      'queryURL': '{url}',
                                      'scraper': 'member'}},
 'xPathScrapers': {'tour': {'scene': {'Title': '//h1',
                                      'Details': '//div[@class="videocontent"]',
                                      'Date': {'selector': '//p[@class="date"]',
                                               'postProcess': [{'replace': [{'regex': '\\s\\|.*$',
                                                                             'with': ''}]},
                                                               {'parseDate': '01/02/2006'}]},
                                      'Performers': {'Name': '//span[@class="tour_update_models"]/a'},
                                      'Tags': {'Name': {'selector': '//p[@class="date"]',
                                                        'postProcess': [{'replace': [{'regex': '^.*Categories:\\s*',
                                                                                      'with': ''}]}],
                                                        'split': ', '}},
                                      'Image': {'selector': '//script[contains(text(),"poster")] | '
                                                            '//img[contains(@src0_1x, '
                                                            '"contentthumb")]/@src0_1x',
                                                'postProcess': [{'replace': [{'regex': '.*?poster="([^"]+).*',
                                                                              'with': '$1'},
                                                                             {'regex': '^',
                                                                              'with': 'https://bbwhighway.com/'},
                                                                             {'regex': '1x',
                                                                              'with': 'full'}]}]},
                                      'Studio': {'Name': {'fixed': 'BBW Highway'}}}},
                   'search': {'scene': {'Title': '//div[@class="update_details"]/a[not(./img)]',
                                        'URL': '//div[@class="update_details"]/a[not(./img)]/@href',
                                        'Date': {'selector': '//div[contains(@class, '
                                                             '"update_date")]',
                                                 'postProcess': [{'parseDate': '01/02/2006'}]},
                                        'Image': {'selector': '//img/@src0_1x',
                                                  'postProcess': [{'replace': [{'regex': '^',
                                                                                'with': 'https://bbwhighway.com/'},
                                                                               {'regex': '1x',
                                                                                'with': 'full'}]}]}}},
                   'member': {'common': {'$excludeUpdates': 'not(ancestor::*[contains(@class, '
                                                            '"category_listing_block")])'},
                              'scene': {'Title': '//div[@class="title_bar"]',
                                        'Details': '//span[@class="update_description"]',
                                        'Date': {'selector': '//div[contains(@class, '
                                                             '"update_date")]',
                                                 'postProcess': [{'parseDate': '01/02/2006'}]},
                                        'Performers': {'Name': '//span[@class="update_models" and '
                                                               '$excludeUpdates]/a'},
                                        'Tags': {'Name': '//span[@class="update_tags"]/a'},
                                        'Image': {'selector': '//img[contains(@src0_1x, '
                                                              '"contentthumb")]/@src0_1x',
                                                  'postProcess': [{'replace': [{'regex': '^',
                                                                                'with': 'https://bbwhighway.com/'},
                                                                               {'regex': '1x',
                                                                                'with': 'full'}]}]}}}},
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

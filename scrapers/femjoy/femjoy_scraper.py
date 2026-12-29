#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Femjoy.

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
SITE = 'femjoy'
SPEC = {'name': 'Femjoy',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['femjoy.com/post/'],
                             'scraper': 'sceneScraper'}],
             'sceneByName': {'action': 'scrapeXPath',
                             'queryURL': 'https://www.femjoy.com/videos?s={}',
                             'scraper': 'sceneSearch'},
             'sceneByFragment': [],
             'sceneByQueryFragment': {'action': 'scrapeXPath',
                                      'queryURL': '{url}',
                                      'scraper': 'sceneScraper'},
             'galleryByURL': [{'action': 'scrapeXPath',
                               'url': ['femjoy.com/post/'],
                               'scraper': 'galleryScraper'}],
             'galleryByFragment': []},
 'xPathScrapers': {'sceneScraper': {'common': {'$performer': "//h1[@class='post_title']/a[not(contains(@class,'add_favorite'))]"},
                                    'scene': {'Title': "//h1[@class='post_title']/span[last()]/text()",
                                              'Studio': {'Name': {'fixed': 'Femjoy'}},
                                              'Date': {'selector': "//h2[@class='post_title']/text()[2]",
                                                       'postProcess': [{'replace': [{'regex': '.*released '
                                                                                              'on\\s+',
                                                                                     'with': None}]},
                                                                       {'parseDate': 'Jan 2, '
                                                                                     '2006'}]},
                                              'Director': {'selector': "//h2[@class='post_title']/a/text()",
                                                           'postProcess': [{'replace': [{'regex': '^FemJoy$',
                                                                                         'with': None}]}]},
                                              'Performers': {'Name': '$performer'},
                                              'Details': {'selector': "//*[@class='post_description']//text()",
                                                          'concat': '\n'},
                                              'Image': "//meta[@name='twitter:image']/@content"}},
                   'sceneSearch': {'common': {'$scene': "//div[@class='post_video']",
                                              '$preview': "//div[@class='post_video']//a[@class='preview']"},
                                   'scene': {'Title': '$preview/@title',
                                             'Date': {'selector': "$scene//span[@class='posted_on']/text()",
                                                      'postProcess': [{'replace': [{'regex': '.*released '
                                                                                             'on\\s+',
                                                                                    'with': None}]},
                                                                      {'parseDate': 'Jan 2, '
                                                                                    '2006'}]},
                                             'URL': {'selector': '$preview/@href',
                                                     'postProcess': [{'replace': [{'regex': '^',
                                                                                   'with': 'https://femjoy.com'}]}]},
                                             'Image': {'selector': '$preview/@data-media-poster'}}},
                   'galleryScraper': {'common': {'$performer': "//h1[@class='post_title']/a[not(contains(@class,'add_favorite'))]"},
                                      'gallery': {'Title': "//h1[@class='post_title']/span[last()]/text()",
                                                  'Studio': {'Name': {'fixed': 'Femjoy'}},
                                                  'Date': {'selector': "//h2[@class='post_title']/text()[2]",
                                                           'postProcess': [{'replace': [{'regex': '.*released '
                                                                                                  'on\\s+',
                                                                                         'with': None}]},
                                                                           {'parseDate': 'Jan 2, '
                                                                                         '2006'}]},
                                                  'Performers': {'Name': '$performer'},
                                                  'Details': {'selector': "//*[@class='post_description']//text()",
                                                              'concat': '\n'}}}},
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

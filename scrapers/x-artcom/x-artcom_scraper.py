#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for X-Art.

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
SITE = 'x-artcom'
SPEC = {'name': 'X-Art',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['x-art.com/videos/', 'x-art.com/members/videos/'],
                             'scraper': 'sceneScraper',
                             'queryURL': '{url}',
                             'queryURLReplace': {'url': [{'regex': '/members/', 'with': '/'}]}}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'galleryByURL': [{'action': 'scrapeXPath',
                               'url': ['x-art.com/galleries/'],
                               'scraper': 'galleryScraper'}],
             'galleryByFragment': []},
 'xPathScrapers': {'sceneScraper': {'common': {'$info': '//div[contains(@class, "columns info")]',
                                               '$featuring': '//div[contains(@class, "columns '
                                                             'info")]/h2[span[contains(., '
                                                             '"featuring")]]'},
                                    'scene': {'Title': '//div[contains(@class, "vid-title")]/h1 | '
                                                       '//div[@class="row info"]//h1',
                                              'Date': {'selector': '$featuring/preceding-sibling::h2[1]',
                                                       'postProcess': [{'parseDate': 'Jan 02, '
                                                                                     '2006'}]},
                                              'Details': {'selector': '$info/p[normalize-space()]',
                                                          'concat': '\n\n'},
                                              'Performers': {'Name': '$featuring/a[normalize-space()]',
                                                             'URLs': '$featuring/a[normalize-space()]/@href'},
                                              'Image': '//div[contains(@class, '
                                                       '"flex-video")]//img[not(contains(@class, '
                                                       '"start"))]/@src',
                                              'Studio': {'Name': {'fixed': 'X-Art'}}}},
                   'galleryScraper': {'common': {'$info': '//div[contains(@class, "columns '
                                                          'info")][h2]',
                                                 '$models': '//div[contains(@class, "columns '
                                                            'info")]/h2[span[contains(., '
                                                            '"Model")]]'},
                                      'gallery': {'Title': '$info/h1',
                                                  'Date': {'selector': '$info/h2[span[contains(., '
                                                                       '"Date")]]/text()',
                                                           'postProcess': [{'parseDate': 'Jan 02, '
                                                                                         '2006'}]},
                                                  'Details': {'selector': '$info//div[contains(@class, '
                                                                          '"description-format")]/p[normalize-space()][not(.//a[contains(@href, '
                                                                          '"/members/")])] | '
                                                                          '$info/p[@id="desc"]',
                                                              'concat': '\n\n'},
                                                  'Performers': {'Name': '$models/a',
                                                                 'URLs': '$models/a/@href'},
                                                  'Studio': {'Name': {'fixed': 'X-Art'}}}}},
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

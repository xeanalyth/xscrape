#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for WhoresHub.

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
SITE = 'whoreshub'
SPEC = {'name': 'WhoresHub',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['https://www.whoreshub.com/'],
                             'scraper': 'sceneScraper'}],
             'sceneByName': {'action': 'scrapeXPath',
                             'queryURL': 'https://www.whoreshub.com/search/{}/',
                             'scraper': 'sceneSearch'},
             'sceneByFragment': [],
             'sceneByQueryFragment': {'action': 'scrapeXPath',
                                      'queryURL': '{url}',
                                      'scraper': 'sceneScraper'}},
 'xPathScrapers': {'sceneSearch': {'common': {'$searchItem': '//div[@id="list_videos_videos_list_search_result_items"]//a[contains(@class, '
                                                             '"item")]'},
                                   'scene': {'Title': '$searchItem/@title',
                                             'URLs': '$searchItem/@href',
                                             'Image': {'selector': '$searchItem//span[@class="thumb-img"]/img/@data-src',
                                                       'postProcess': [{'replace': [{'regex': '^',
                                                                                     'with': 'https:'}]}]}}},
                   'sceneScraper': {'scene': {'Title': '//h1',
                                              'Details': '//div[@class="text text-description"][. '
                                                         '!= "-" and . != //h1]',
                                              'URLs': '//div[@id="tab3"]//input/@value',
                                              'Tags': {'Name': '//div[@class="info-wrap"]//ul[@class="tags-list"]//a'},
                                              'Performers': {'Name': {'selector': '//script[contains(., '
                                                                                  '"video_models: '
                                                                                  '\'")][not(contains(., '
                                                                                  '"video_models: '
                                                                                  '\'\'"))]',
                                                                      'postProcess': [{'replace': [{'regex': "(?s).*video_models:\\s*'([^']*)'.*",
                                                                                                    'with': '$1'}]}],
                                                                      'split': ', '}},
                                              'Image': {'selector': '//meta[@property="og:image"]/@content',
                                                        'postProcess': [{'replace': [{'regex': '^',
                                                                                      'with': 'https:'}]}]}}}},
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

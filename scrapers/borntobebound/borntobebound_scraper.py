#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BornToBeBound.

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
SITE = 'borntobebound'
SPEC = {'name': 'BornToBeBound',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['https://borntobebound.com/updates/'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': '//h2[@class="art-PostHeader"]/a',
                                              'Code': '//input[@name="comment_post_ID"]/@value',
                                              'Details': {'selector': '//div[@class="art-PostContent"][.//div[@id="gallery-1"]]/*[self::p '
                                                                      'or self::div] '
                                                                      '[preceding-sibling::div[@id="gallery-1"]] '
                                                                      '[normalize-space(.)] '
                                                                      '[not(starts-with(normalize-space(.), '
                                                                      '"run time"))] '
                                                                      '[not(contains(translate(., '
                                                                      '"ABCDEFGHIJKLMNOPQRSTUVWXYZ", '
                                                                      '"abcdefghijklmnopqrstuvwxyz"), '
                                                                      '"right click here"))] '
                                                                      '[not(contains(translate(., '
                                                                      '"ABCDEFGHIJKLMNOPQRSTUVWXYZ", '
                                                                      '"abcdefghijklmnopqrstuvwxyz"), '
                                                                      '"free preview clip"))]',
                                                          'concat': '\n\n',
                                                          'postProcess': [{'replace': [{'regex': '(?i)run '
                                                                                                 'time(\\s+\\w+)?\\s+\\d+\\s+minutes?(\\s+and\\s+\\d+\\s+seconds?)?\\.?',
                                                                                        'with': ''}]}]},
                                              'Date': {'selector': '//div[@class="art-PostMetadataHeader"]/div[contains(@class,"art-metadata-icons")]',
                                                       'postProcess': [{'replace': [{'regex': '(st|nd|rd|th),',
                                                                                     'with': ''}]},
                                                                       {'parseDate': 'January 2 '
                                                                                     '2006'}]},
                                              'Studio': {'Name': {'fixed': 'Born to be Bound'}},
                                              'Image': {'selector': '(//div[@id="gallery-1"]//img/@src)[1]',
                                                        'postProcess': [{'replace': [{'regex': '-150x150',
                                                                                      'with': ''}]}]},
                                              'Performers': {'Name': '//a[@rel="tag"]'},
                                              'Tags': {'Name': '//a[@rel="tag"]'}}}},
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

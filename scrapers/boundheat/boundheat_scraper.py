#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Bound Heat.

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
SITE = 'boundheat'
SPEC = {'name': 'Bound Heat',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['boundheat.com'],
                             'scraper': 'sceneScraper'}],
             'sceneByName': {'action': 'scrapeXPath',
                             'queryURL': 'https://www.boundheat.com/search?search={}',
                             'scraper': 'sceneSearch'},
             'sceneByFragment': [],
             'sceneByQueryFragment': {'action': 'scrapeXPath',
                                      'queryURL': '{url}',
                                      'scraper': 'sceneScraper'}},
 'xPathScrapers': {'sceneSearch': {'common': {'$card': '//div[@class="media-box"]'},
                                   'scene': {'Title': '$card/h2[@class="media-box__description"]/a',
                                             'URL': {'selector': '$card/a[@class="media-box__img-container"]/@href',
                                                     'postProcess': [{'replace': [{'regex': '(.*)',
                                                                                   'with': 'https://www.boundheat.com$1'}]}]},
                                             'Image': {'selector': '$card//img[@class="media-box__img"]/@src',
                                                       'postProcess': [{'replace': [{'regex': '(.*)',
                                                                                     'with': 'https://www.boundheat.com$1'}]}]}}},
                   'sceneScraper': {'common': {'$content': '//div[@class="[ product ]  [ row ]"]'},
                                    'scene': {'Title': '$content//h1[@class="heading '
                                                       'heading--large"]',
                                              'Details': '$content//div[@class="product__description"]',
                                              'Performers': {'Name': '$content//div[@class="[ '
                                                                     'product__star-name ]  [ '
                                                                     'media-body ]"]'},
                                              'Image': {'selector': '$content//img[@class="img-responsive"]/@src',
                                                        'postProcess': [{'replace': [{'regex': '(.*)',
                                                                                      'with': 'https://www.boundheat.com$1'}]}]},
                                              'URL': {'selector': '$content//img[@class="img-responsive"]/@src',
                                                      'postProcess': [{'replace': [{'regex': '/([^/]*)/.*',
                                                                                    'with': 'https://www.boundheat.com/video/$1'}]}]},
                                              'Studio': {'Name': {'fixed': 'Bound Heat'}}}}},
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

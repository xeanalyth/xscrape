#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Fetishnetwork.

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
SITE = 'fetishnetwork'
SPEC = {'name': 'Fetishnetwork',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['fetishnetwork.com/t2/showgal'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': {'selector': '//title',
                                                        'postProcess': [{'replace': [{'regex': '^(.+)(?:\\s\\|).+$',
                                                                                      'with': '$1'}]}]},
                                              'Details': {'selector': '//div[contains(@class,"description-long-text")]//text()\n'
                                                                      '|//span[@class="vg_description-scene"]/text()\n'
                                                                      '|//span[@class="strong"][contains(text(), '
                                                                      '"Description")]/following-sibling::text()\n'
                                                                      '|//div[contains(@class, '
                                                                      '"description")]//div[contains(@class, '
                                                                      '"scene-desc")]\n',
                                                          'postProcess': [{'replace': [{'regex': 'Description:\\s?',
                                                                                        'with': None},
                                                                                       {'regex': '�',
                                                                                        'with': None}]}]},
                                              'Date': {'selector': '//div[contains(@class,"date-section")]/h4[@class="light-grey"]\n'
                                                                   '|//span[@class="vg_dateadded"]\n'
                                                                   '|//span[contains(text(), '
                                                                   '"Added")]/text()\n'
                                                                   '|//div[contains(@class, '
                                                                   '"date-views")]/span[1]\n',
                                                       'postProcess': [{'replace': [{'regex': 'Added:\\s',
                                                                                     'with': None}]},
                                                                       {'parseDate': 'January 2, '
                                                                                     '2006'}]},
                                              'Image': {'selector': '//video/@poster\n'
                                                                    '|//div[@class="banner-img-single"]/img/@src\n'
                                                                    '|//div[@class="banner-img '
                                                                    'banner-img-one"]/img/@src\n'
                                                                    '|//div[@class="display-panel"]/img/@src\n'
                                                                    '|(//img[contains(@src,"content/flash/")]/@src)[1]\n',
                                                        'postProcess': [{'replace': [{'regex': '^',
                                                                                      'with': 'http://www.fetishnetwork.com/t2/'}]}]},
                                              'Studio': {'Name': {'selector': '//span[@class="white-text"]\n'
                                                                              '|//div[@id="header"][1]/h1/a/text()\n'
                                                                              '|//span[@class="vg_attribute-title"][contains(text(), '
                                                                              '"Site")]/following-sibling::a[1]\n'
                                                                              '|/html/head/title\n',
                                                                  'postProcess': [{'replace': [{'regex': '^.*Scene '
                                                                                                         'by(.+)$',
                                                                                                'with': '$1'},
                                                                                               {'regex': '\\sVideos',
                                                                                                'with': None},
                                                                                               {'regex': '\\.com',
                                                                                                'with': None},
                                                                                               {'regex': 'BDSM',
                                                                                                'with': 'Bdsm'},
                                                                                               {'regex': 'FemDom',
                                                                                                'with': 'Femdom'},
                                                                                               {'regex': '[A-Z][^A-Z]+|[A-Z]+$',
                                                                                                'with': '$0 '}]}]}},
                                              'Performers': {'Name': {'selector': '//a[contains(text(),"Lesbian")]/following::h3/text()[contains(., '
                                                                                  '", ")]\n'
                                                                                  '|//video/@poster\n'
                                                                                  '|//div[@class="display-panel"]/img/@src\n',
                                                                      'split': ', ',
                                                                      'postProcess': [{'replace': [{'regex': '^.+\\d_(.*?)(?:_\\d+)?(?:_video/thumbs|_1//thumbs).+$',
                                                                                                    'with': '$1'},
                                                                                                   {'regex': '_',
                                                                                                    'with': ' '}]}]}}}}},
 'jsonScrapers': {},
 'driver': {'headers': [{'Key': 'User-Agent', 'Value': 'stash-scraper/1.0'}]}}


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

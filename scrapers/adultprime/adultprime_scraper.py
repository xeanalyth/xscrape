#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AdultPrime.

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
SITE = 'adultprime'
SPEC = {'name': 'AdultPrime',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['adultprime.com/studios/video'],
                             'scraper': 'mainSite'},
                            {'action': 'scrapeXPath',
                             'url': ['adult-prime.com/video.php',
                                     'adult-prime.com/video/',
                                     'adult-prime.com/de/video/',
                                     'adult-prime.com/nl/video/'],
                             'queryURL': '{url}',
                             'queryURLReplace': {'url': [{'regex': '(adult-prime\\.com)/(?:de|nl)/',
                                                          'with': '$1/'}]},
                             'scraper': 'secondarySite'}],
             'sceneByName': {'action': 'scrapeXPath',
                             'queryURL': 'https://adultprime.com/studios/search?q={}',
                             'scraper': 'searchMainSite'},
             'sceneByFragment': [],
             'sceneByQueryFragment': {'action': 'scrapeXPath',
                                      'queryURL': '{url}',
                                      'scraper': 'mainSite'}},
 'xPathScrapers': {'searchMainSite': {'common': {'$scenes': '//ul[@id="studio-videos-container"]'},
                                      'scene': {'Title': '$scenes//span[contains(@class, '
                                                         '"description-title")]',
                                                'Date': {'selector': '$scenes//span[@class="description-releasedate"]',
                                                         'postProcess': [{'parseDate': 'Jan 02, '
                                                                                       '2006'}]},
                                                'URLs': {'selector': '$scenes//a[@class="absolute"]/@href',
                                                         'postProcess': [{'replace': [{'regex': '^',
                                                                                       'with': 'https://adultprime.com'}]}]},
                                                'Image': '$scenes//div[contains(@class, '
                                                         "'ap-slider-img')]/@data-src"}},
                   'mainSite': {'common': {'$scene': '//div[@class="update-info-container"]'},
                                'scene': {'Title': '//div[@class="ap-breadcrumbs"]//li[contains(@class, '
                                                   '"active-crumb")]',
                                          'Date': {'selector': '//div[@id="theatre-row"]//span[@class="description-releasedate"]',
                                                   'postProcess': [{'parseDate': '02-01-2006'}]},
                                          'URLs': '//link[@rel="canonical"]/@href',
                                          'Details': {'selector': '//p[contains(@class, '
                                                                  '"ap-limited-description-text")]',
                                                      'postProcess': [{'replace': [{'regex': '([?!.])(\\w)',
                                                                                    'with': '$1\n'
                                                                                            '\n'
                                                                                            '$2'}]}]},
                                          'Image': {'selector': '//div[@id="theatre-row"]//video/@poster '
                                                                '| '
                                                                '//div[@id="theatre-row"]//div[contains(@class, '
                                                                '"video-wrapper")]//div[contains(@style,"background-image:") '
                                                                'and '
                                                                'not(contains(@style,"player-placeholder.gif"))]/@style',
                                                    'postProcess': [{'replace': [{'regex': '.+url\\(\\"?(.+)\\"?\\).+',
                                                                                  'with': '$1'}]}]},
                                          'Code': {'selector': '//link[@rel="canonical"]/@href',
                                                   'postProcess': [{'replace': [{'regex': '.+?(\\d+)$',
                                                                                 'with': '$1'}]}]},
                                          'Performers': {'Name': '$scene//b[contains(.,"Performer")]/following-sibling::a'},
                                          'Studio': {'Name': '$scene//b[contains(.,"Studio")]/a | '
                                                             '$scene//b[contains(.,"Studio")]/following-sibling::a'},
                                          'Tags': {'Name': '$scene//b[contains(.,"Niches")]/following-sibling::a'}}},
                   'secondarySite': {'scene': {'Title': '//h1[@class="vhero-title"]',
                                               'URLs': {'selector': '//link[@rel="canonical"]/@href '
                                                                    '| '
                                                                    '//img[@class="vhero-bg"]/@src',
                                                        'postProcess': [{'replace': [{'regex': '.*/(\\d+)/[^/]*\\.jpg$',
                                                                                      'with': 'https://adultprime.com/studios/video/$1'}]}]},
                                               'Details': '//p[@class="vhero-desc"]',
                                               'Date': {'selector': '//span[@class="vhero-meta-item"][contains(.,",")]',
                                                        'postProcess': [{'parseDate': 'January 2, '
                                                                                      '2006'}]},
                                               'Image': '//img[@class="vhero-bg"]/@src',
                                               'Code': {'selector': '//img[@class="vhero-bg"]/@src',
                                                        'postProcess': [{'replace': [{'regex': '.*/(\\d+)/[^/]*$',
                                                                                      'with': '$1'}]}]},
                                               'Studio': {'Name': '//a[@class="vhero-eyebrow"]/img/@alt'},
                                               'Performers': {'Name': '//a[contains(@class, '
                                                                      '"video-model-chip")]/span'},
                                               'Tags': {'Name': {'selector': '//img[@class="vhero-bg"]/@src',
                                                                 'postProcess': [{'replace': [{'regex': '.*/(\\d+)/[^/]*$',
                                                                                               'with': 'https://adultprime.com/studios/video/$1'}]},
                                                                                 {'subScraper': {'selector': '//div[@class="update-info-container"]//b[contains(.,"Niches")]/following-sibling::a',
                                                                                                 'concat': '|'}}],
                                                                 'split': '|'}}}}},
 'jsonScrapers': {},
 'driver': {'cookies': [{'CookieURL': 'https://adult-prime.com',
                         'Cookies': [{'Name': 'ap_lang',
                                      'Domain': 'adult-prime.com',
                                      'Value': 'en',
                                      'Path': '/'}]}]}}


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

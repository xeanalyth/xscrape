#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for GayAdultEmpire.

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
SITE = 'gayadultempire'
SPEC = {'name': 'GayAdultEmpire',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['gaydvdempire.com/clip/', 'gayempire.com/clip/'],
                             'queryURL': '{url}',
                             'queryURLReplace': {'url': [{'regex': '^(https?://(?:www\\.)?)gayempire\\.com',
                                                          'with': '${1}gaydvdempire.com'}]},
                             'scraper': 'clipScraper'},
                            {'action': 'scrapeXPath',
                             'url': ['gaydvdempire.com', 'gayempire.com'],
                             'queryURL': '{url}',
                             'queryURLReplace': {'url': [{'regex': '^(https?://(?:www\\.)?)gayempire\\.com',
                                                          'with': '${1}gaydvdempire.com'}]},
                             'scraper': 'sceneScraper'}],
             'sceneByName': {'action': 'scrapeXPath',
                             'queryURL': 'https://www.gaydvdempire.com/vod/search?q={}',
                             'scraper': 'sceneSearch'},
             'sceneByFragment': [],
             'sceneByQueryFragment': {'action': 'scrapeXPath',
                                      'queryURL': '{url}',
                                      'scraper': 'sceneScraper'},
             'groupByURL': [{'action': 'scrapeXPath',
                             'url': ['gaydvdempire.com', 'gayempire.com'],
                             'queryURL': '{url}',
                             'queryURLReplace': {'url': [{'regex': '^(https?://(?:www\\.)?)gayempire\\.com',
                                                          'with': '${1}gaydvdempire.com'}]},
                             'scraper': 'movieScraper'}]},
 'xPathScrapers': {'sceneSearch': {'scene': {'Title': '//a[@class="boxcover"]/img/@title',
                                             'URLs': {'selector': '//a[@class="boxcover"]/@href',
                                                      'postProcess': [{'replace': [{'regex': '^',
                                                                                    'with': 'https://www.gaydvdempire.com'}]}]},
                                             'Image': '//a[@class="boxcover"]/img/@src'}},
                   'movieScraper': {'group': {'Name': '//h1[contains(@class, '
                                                      '"movie-page__heading__title")]/text()',
                                              'Director': '//a[@label="Director"]',
                                              'Duration': {'selector': '//small[contains(text(), '
                                                                       '"Length")]/following-sibling::text()',
                                                           'postProcess': [{'replace': [{'regex': ' '
                                                                                                  'hrs. ',
                                                                                         'with': ':'},
                                                                                        {'regex': ' '
                                                                                                  'mins.',
                                                                                         'with': ':00'}]}]},
                                              'Date': {'selector': '//small[contains(text(), '
                                                                   '"Released")]/following-sibling::text()',
                                                       'postProcess': [{'parseDate': 'Jan 02 '
                                                                                     '2006'}]},
                                              'Synopsis': {'selector': '//div[@class="synopsis-content"]/p',
                                                           'concat': '\n\n'},
                                              'Studio': {'Name': '//a[@label="Studio"]'},
                                              'Tags': {'Name': '//div[h2[contains(.,\'Categories\')]]//a[@label="Category"]'},
                                              'FrontImage': '//a[@id="front-cover"]/@data-href',
                                              'BackImage': '//a[@id="back-cover"]/@href',
                                              'URLs': '//link[@rel="canonical"]/@href'}},
                   'sceneScraper': {'common': {'$performer': '//a[@label="Performer"]'},
                                    'scene': {'Title': '//h1[contains(@class, '
                                                       '"movie-page__heading__title")]/text()',
                                              'Director': '//a[@label="Director"]',
                                              'Details': {'selector': '//div[@class="synopsis-content"]/p',
                                                          'concat': '\n\n'},
                                              'Date': {'selector': '//small[contains(text(), '
                                                                   '"Released")]/following-sibling::text()',
                                                       'postProcess': [{'parseDate': 'Jan 02 '
                                                                                     '2006'}]},
                                              'ProductionDate': {'selector': '//li[small[contains(text(), '
                                                                             '"Production Year")]]',
                                                                 'postProcess': [{'replace': [{'regex': '.*(\\d{4}).*',
                                                                                               'with': '$1'}]}]},
                                              'Image': '//a[@id="front-cover"]/@data-href',
                                              'Studio': {'Name': '//a[@label="Studio"]'},
                                              'Groups': {'Name': '//h1[contains(@class, '
                                                                 '"movie-page__heading__title")]/text()',
                                                         'URLs': '//link[@rel="canonical"]/@href'},
                                              'Tags': {'Name': '//div[h2[contains(.,\'Categories\')]]//a[@label="Category"]'},
                                              'Performers': {'Name': '$performer',
                                                             'URLs': {'selector': '$performer/@href',
                                                                      'postProcess': [{'replace': [{'regex': '^',
                                                                                                    'with': 'https://www.gaydvdempire.com'}]}]}},
                                              'URLs': '//link[@rel="canonical"]/@href'}},
                   'clipScraper': {'common': {'$byStudio': '//a[@label="Studio" and '
                                                           'preceding-sibling::text()[normalize-space(.)="by"]]',
                                              '$fromMovie': '//a[@label="Studio" and '
                                                            'preceding-sibling::text()[normalize-space(.)="from"]]',
                                              '$clipPerformer': '//a[@label="Clip Performer"]'},
                                   'scene': {'Title': {'selector': '//h1[contains(@class, '
                                                                   '"clip-page__detail__title__primary")] '
                                                                   '| $fromMovie',
                                                       'concat': '__SEP__',
                                                       'postProcess': [{'replace': [{'regex': '(Scene '
                                                                                              '\\d+)__SEP__(.*)',
                                                                                     'with': '$1, '
                                                                                             '$2'},
                                                                                    {'regex': '(.*)__SEP__.*',
                                                                                     'with': '$1'}]}]},
                                             'Studio': {'Name': '$byStudio'},
                                             'Groups': {'Name': '$fromMovie',
                                                        'URLs': {'selector': '$fromMovie/@href',
                                                                 'postProcess': [{'replace': [{'regex': '^',
                                                                                               'with': 'https://www.gaydvdempire.com'}]}]}},
                                             'Performers': {'Name': '$clipPerformer',
                                                            'URLs': {'selector': '$clipPerformer/@href',
                                                                     'postProcess': [{'replace': [{'regex': '^',
                                                                                                   'with': 'https://www.gaydvdempire.com'}]}]}},
                                             'Image': {'selector': '(//*[@data-tid]/@data-tid)[1] '
                                                                   '| '
                                                                   '//a[@id="front-cover"]/img/@src',
                                                       'concat': '__SEP__',
                                                       'postProcess': [{'replace': [{'regex': '(\\d+).*/(\\d+)[^/]*$',
                                                                                     'with': 'https://imgs1cdn.adultempire.com/backdrop/6000/$2%5f$1/scene-1.jpg'}]}]}}}},
 'jsonScrapers': {},
 'driver': {'cookies': [{'CookieURL': 'https://www.gaydvdempire.com',
                         'Cookies': [{'Name': 'ageConfirmed',
                                      'Domain': 'www.gaydvdempire.com',
                                      'Value': 'true',
                                      'Path': '/'}]},
                        {'CookieURL': 'https://www.gayempire.com',
                         'Cookies': [{'Name': 'ageConfirmed',
                                      'Domain': 'www.gayempire.com',
                                      'Value': 'true',
                                      'Path': '/'}]},
                        {'CookieURL': 'https://www.gaydvdempire.com',
                         'Cookies': [{'Name': 'etoken',
                                      'Domain': 'www.gaydvdempire.com',
                                      'Value': '',
                                      'Path': '/'}]},
                        {'CookieURL': 'https://www.gayempire.com',
                         'Cookies': [{'Name': 'etoken',
                                      'Domain': 'www.gayempire.com',
                                      'Value': '',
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

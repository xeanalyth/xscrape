#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for BoyFun.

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
SITE = 'boyfun'
SPEC = {'name': 'BoyFun',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['boyfun.com/video', 'jawked.com/video'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['boyfun.com/model', 'jawked.com/model'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': "//span[@class='title']/text()",
                                              'Image': '//video/@poster | '
                                                       '//div[@class="video-poster"]/img/@src',
                                              'Date': {'selector': "//*[span[@class='heading' and "
                                                                   "contains(.,'Added')]]/span[@class='content']",
                                                       'postProcess': [{'replace': [{'regex': '(st|[nr]d|th)',
                                                                                     'with': ''}]},
                                                                       {'parseDate': 'Jan 2, '
                                                                                     '2006'}]},
                                              'Details': {'selector': "//div[@class='content-information-description']/p/text()"},
                                              'Performers': {'Name': "//*[span[@class='heading' "
                                                                     'and '
                                                                     "contains(.,'Starring')]]/span[@class='content']/a",
                                                             'URLs': "//*[span[@class='heading' "
                                                                     'and '
                                                                     "contains(.,'Starring')]]/span[@class='content']/a/href()"},
                                              'Studio': {'Name': {'selector': "//div[@class='logo-holder']/a/@href",
                                                                  'postProcess': [{'replace': [{'regex': '.+?\\.([^\\.]+).+',
                                                                                                'with': '$1'}]},
                                                                                  {'map': {'boyfun': 'BoyFun',
                                                                                           'jawked': 'Jawked'}}]}}}},
                   'performerScraper': {'performer': {'Name': "//section[@class='model-section']//img/@alt",
                                                      'Image': "//section[@class='model-section']//img/@src",
                                                      'Country': "//li[span[contains(.,'Nationality')]]/span[@class='value']",
                                                      'Height': {'selector': "//li[span[contains(.,'Height')]]/span[@class='value']",
                                                                 'postProcess': [{'replace': [{'regex': '(\\d+)\\s*cm.+',
                                                                                               'with': '$1'}]}]},
                                                      'Weight': {'selector': "//li[span[contains(.,'Weight')]]/span[@class='value']",
                                                                 'postProcess': [{'replace': [{'regex': '(\\d+)\\s*kg.+',
                                                                                               'with': '$1'}]}]},
                                                      'PenisLength': {'selector': "//li[span[contains(.,'Dick "
                                                                                  "Size')]]/span[@class='value']",
                                                                      'postProcess': [{'replace': [{'regex': '^',
                                                                                                    'with': '0.'}]},
                                                                                      {'feetToCm': 'true'}]},
                                                      'Circumcised': "//li[span[contains(.,'Cut/Uncut')]]/span[@class='value']",
                                                      'Tags': {'Name': "//li[span[contains(.,'Role')]]/span[@class='value']"}}}},
 'jsonScrapers': {},
 'driver': {'cookies': [{'CookieURL': 'https://www.boyfun.com',
                         'Cookies': [{'Name': 'warningHidden',
                                      'Value': 'hide',
                                      'Domain': 'www.boyfun.com',
                                      'Path': '/'}]},
                        {'CookieURL': 'https://www.jawked.com',
                         'Cookies': [{'Name': 'warningHidden',
                                      'Value': 'hide',
                                      'Domain': 'www.jawked.com',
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

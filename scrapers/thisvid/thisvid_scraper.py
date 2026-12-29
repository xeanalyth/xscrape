#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for ThisVid.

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
SITE = 'thisvid'
SPEC = {'name': 'ThisVid',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['thisvid.com'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['thisvid.com'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'sceneScraper': {'common': {'$container': "//div[@class='container']",
                                               '$desc': '//ul[@class="description"]'},
                                    'scene': {'Title': "$container//div[@class='headline']//h1",
                                              'Image': '//meta[@property="og:image"]/@content',
                                              'URLs': '//link[@rel="canonical"]/@href',
                                              'Tags': {'Name': '$desc//li//a[contains(@href,"/tags/") '
                                                               'or '
                                                               'contains(@href,"/categories/")]'},
                                              'Details': '$desc//li//p/text()',
                                              'Code': {'selector': '//meta[@property="og:video:url"]/@content',
                                                       'postProcess': [{'replace': [{'regex': '.+/(\\d+)/?$',
                                                                                     'with': '$1'}]}]}}},
                   'performerScraper': {'common': {'$profileCaseL': '//div[@class="profile"]//div[@class="case"]//div[@class="case-left"]',
                                                   '$profileCaseR': '//div[@class="profile"]//div[@class="case"]//div[@class="case-right"]'},
                                        'performer': {'Name': '$profileCaseL//span[contains(text(),"Name")]/strong|//div[@class="profile-menu"]//div[@class="headline"]//h2',
                                                      'Birthdate': {'selector': '$profileCaseL//span[contains(text(),"Birth")]/strong',
                                                                    'postProcess': [{'parseDate': '02 '
                                                                                                  'January, '
                                                                                                  '2006'},
                                                                                    {'parseDate': '2006-01-02'}]},
                                                      'Country': {'selector': '$profileCaseL//span[contains(text(),"Country") '
                                                                              'or '
                                                                              'contains(text(),"Location")]/strong',
                                                                  'postProcess': [{'replace': [{'regex': '^.*,\\s*',
                                                                                                'with': ''}]},
                                                                                  {'map': {'United States': 'USA'}}]},
                                                      'Gender': '$profileCaseR//span[contains(text(),"Gender")]/strong',
                                                      'Image': '//div[@class="avatar"]/img[not(contains(@src,"no-avatar"))]/@src'}}},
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

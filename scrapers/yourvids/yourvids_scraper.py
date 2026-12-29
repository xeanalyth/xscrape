#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for YourVids.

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
SITE = 'yourvids'
SPEC = {'name': 'YourVids',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['yourvids.com/vids/'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['yourvids.com/', 'yourvids.com/creators/'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'sceneScraper': {'common': {'$creator': '//div[contains(@class, '
                                                           '"video-creator-group")]//a[contains(@class, '
                                                           '"video-creator-identity")]'},
                                    'scene': {'Title': '//div[contains(@class, '
                                                       '"video-details")]//h1',
                                              'Details': '//div[@id="videoDescription"]/div[contains(@class, '
                                                         '"rich-text-content")]',
                                              'Date': {'selector': '//meta[@property="video:release_date"]/@content',
                                                       'postProcess': [{'replace': [{'regex': '^(\\d{4}-\\d{2}-\\d{2}).*',
                                                                                     'with': '$1'}]},
                                                                       {'parseDate': '2006-01-02'}]},
                                              'Image': '//meta[@property="og:image"]/@content',
                                              'URLs': '//link[@rel="canonical"]/@href',
                                              'Studio': {'Name': '$creator/@title',
                                                         'URLs': '$creator/@href'},
                                              'Performers': {'Name': '$creator/@title',
                                                             'URLs': '$creator/@href'},
                                              'Tags': {'Name': {'selector': '//a[contains(@href, '
                                                                            '"/vids/tag/")]',
                                                                'postProcess': [{'replace': [{'regex': '^#',
                                                                                              'with': ''}]}]}}}},
                   'performerScraper': {'common': {'$bio': '//div[@id="content-bio"]'},
                                        'performer': {'Name': '//h1[@id="creatorName"]',
                                                      'Disambiguation': '//p[@id="creatorSubtitle"]',
                                                      'Details': {'selector': '$bio//div[contains(@class, '
                                                                              '"rich-text-content")]//p',
                                                                  'concat': '\n\n'},
                                                      'Country': '//p[text()="Location"]/following-sibling::p',
                                                      'Ethnicity': '//p[text()="Ethnicity"]/following-sibling::p',
                                                      'Gender': {'selector': '//p[text()="Pronouns"]/following-sibling::p',
                                                                 'postProcess': [{'map': {'She/Her': 'female',
                                                                                          'she/her': 'female',
                                                                                          'He/Him': 'male',
                                                                                          'he/him': 'male',
                                                                                          'They/Them': 'non_binary',
                                                                                          'they/them': 'non_binary'}}]},
                                                      'URLs': '//link[@rel="canonical"]/@href | '
                                                              '$bio//a[starts-with(@href, "http") '
                                                              'and not(contains(@href, '
                                                              '"yourvids.com"))]/@href',
                                                      'Images': '(//div[contains(@class, '
                                                                '"skeleton-avatar")]/img/@src)[1]',
                                                      'Tags': {'Name': {'selector': '$bio//a[contains(@href, '
                                                                                    '"/creators/tag/")]',
                                                                        'postProcess': [{'replace': [{'regex': '^#',
                                                                                                      'with': ''}]}]}}}}},
 'jsonScrapers': {},
 'driver': {'headers': [{'Key': 'User-Agent', 'Value': 'stash-scraper/1.0'}],
            'cookies': [{'CookieURL': 'https://yourvids.com/',
                         'Cookies': [{'Name': 'ageVerified',
                                      'Domain': 'yourvids.com',
                                      'Value': 'true',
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

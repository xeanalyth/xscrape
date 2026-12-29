#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Baberotica.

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
SITE = 'baberotica'
SPEC = {'name': 'Baberotica',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['avidolz.com',
                                     'baberotica.com',
                                     'baberoticavr.com',
                                     'hamezo.com',
                                     'nucosplay.com',
                                     'suckmevr.com',
                                     'teenthais.com',
                                     'vrpornpass.com'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['avidolz.com',
                                         'baberotica.com',
                                         'baberoticavr.com',
                                         'hamezo.com',
                                         'nucosplay.com',
                                         'suckmevr.com',
                                         'teenthais.com',
                                         'vrpornpass.com'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': '//div[@class="scene-head"]/h1',
                                              'Performers': {'Name': '//div[@class="scene-head"]//li[@class="g"]/a',
                                                             'URLs': '//div[@class="scene-head"]//li[@class="g"]/a/@href'},
                                              'Date': {'selector': '//script[@type="application/ld+json"][contains(., '
                                                                   '"uploadDate")]',
                                                       'postProcess': [{'replace': [{'regex': '(?s).*"uploadDate":"(\\d{4}-\\d{2}-\\d{2}).*',
                                                                                     'with': '$1'}]},
                                                                       {'parseDate': '2006-01-02'}]},
                                              'Tags': {'Name': '//p[@class="tags"]/a'},
                                              'Details': {'selector': '//div[@class="desc"]/p | '
                                                                      '//div[@class="desc"][not(p)]',
                                                          'concat': '\n\n'},
                                              'Image': {'selector': '//button[@class="player"]/img/@src '
                                                                    '| '
                                                                    '//a[@class="still"]/img/@src',
                                                        'postProcess': [{'replace': [{'regex': '/cache/[^/]+/\\d+/',
                                                                                      'with': '/cache/1280x720/'}]}]},
                                              'URLs': '//link[@rel="canonical"]/@href',
                                              'Studio': {'Name': {'selector': '//link[@rel="canonical"]/@href',
                                                                  'postProcess': [{'replace': [{'regex': '^(https?://[^/]+/).*',
                                                                                                'with': '$1'}]},
                                                                                  {'map': {'https://avidolz.com/': 'AvIdolz',
                                                                                           'https://baberotica.com/': 'Baberotica',
                                                                                           'https://baberoticavr.com/': 'BaberoticaVR',
                                                                                           'https://hamezo.com/': 'Hamezo',
                                                                                           'https://nucosplay.com/': 'Nu '
                                                                                                                     'Cosplay',
                                                                                           'https://suckmevr.com/': 'SuckMeVR',
                                                                                           'https://teenthais.com/': 'TeenThais',
                                                                                           'https://vrpornpass.com/': 'VR '
                                                                                                                      'PornPass'}}]}}}},
                   'performerScraper': {'common': {'$profile': '//dl[@class="profile"]/dt'},
                                        'performer': {'Name': '//div[@class="mhead"]/h1',
                                                      'Aliases': '$profile[.="Japanese '
                                                                 'name"]/following-sibling::dd[1]',
                                                      'Gender': {'fixed': 'Female'},
                                                      'Country': '$profile[.="From"]/following-sibling::dd[1]',
                                                      'Height': {'selector': '$profile[.="Height"]/following-sibling::dd[1]',
                                                                 'postProcess': [{'replace': [{'regex': '(\\d+) '
                                                                                                        '?cm.*',
                                                                                               'with': '$1'}]}]},
                                                      'Weight': {'selector': '$profile[.="Weight"]/following-sibling::dd[1]',
                                                                 'postProcess': [{'replace': [{'regex': '(\\d+) '
                                                                                                        '?kg.*',
                                                                                               'with': '$1'}]}]},
                                                      'Measurements': {'selector': '$profile[.="Measurements" '
                                                                                   'or '
                                                                                   '.="Cup"]/following-sibling::dd[1]',
                                                                       'concat': '-',
                                                                       'postProcess': [{'replace': [{'regex': '^B(\\d+) '
                                                                                                              'W(\\d+) '
                                                                                                              'H(\\d+)-?(\\D*)$',
                                                                                                     'with': '${1}${4}-${2}-${3}'},
                                                                                                    {'regex': '^\\D*$',
                                                                                                     'with': None}]}]},
                                                      'HairColor': '$profile[.="Hair"]/following-sibling::dd[1]',
                                                      'Details': {'selector': '//div[@class="bio"]/p',
                                                                  'concat': '\n\n'},
                                                      'URLs': '//link[@rel="canonical"]/@href',
                                                      'Images': {'selector': '//div[@class="pic"]/img/@src',
                                                                 'postProcess': [{'replace': [{'regex': '/cache/[^/]+/\\d+/',
                                                                                               'with': '/cache/1280x720/'}]}]}}}},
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

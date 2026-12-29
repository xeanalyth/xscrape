#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Pornopedia.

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
SITE = 'pornopedia'
SPEC = {'name': 'Pornopedia',
 'actions': {'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['pornopedia.com'],
                                 'queryURL': '{url}',
                                 'queryURLReplace': {'url': [{'regex': '://www\\.pornopedia\\.com/',
                                                              'with': '://en.pornopedia.com/'}]},
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'performerScraper': {'common': {'$bio': '//table[contains(@class, '
                                                           '"biography")]'},
                                        'performer': {'Name': '//h1[@id="firstHeading"]',
                                                      'Birthdate': {'selector': '$bio//th[text()="Date '
                                                                                'of '
                                                                                'birth:"]/following-sibling::td',
                                                                    'postProcess': [{'javascript': 'const '
                                                                                                   'date '
                                                                                                   '= '
                                                                                                   'value.match(/\\w+ '
                                                                                                   '\\d+, '
                                                                                                   '\\d{4}/) '
                                                                                                   '|| '
                                                                                                   'value.match(/\\d{4}/);\n'
                                                                                                   'return '
                                                                                                   'date '
                                                                                                   '? '
                                                                                                   'date[0] '
                                                                                                   ': '
                                                                                                   '"";\n'},
                                                                                    {'parseDate': 'January '
                                                                                                  '2, '
                                                                                                  '2006'}]},
                                                      'Country': '$bio//th[text()="Nationality:"]/following-sibling::td',
                                                      'Measurements': {'selector': '$bio//th[text()="Measurements:"]/following-sibling::td[contains(., '
                                                                                   '" cm")] | '
                                                                                   '$bio//th[text()="Bra '
                                                                                   'size:"]/following-sibling::td[not(ancestor::table//th[text()="Measurements:"]/following-sibling::td[contains(., '
                                                                                   '" cm")])]',
                                                                       'postProcess': [{'replace': [{'regex': '^.*?(\\d+-\\d+-\\d+) '
                                                                                                              'cm.*$',
                                                                                                     'with': '$1'}]}]},
                                                      'EyeColor': '$bio//th[text()="Eye '
                                                                  'color:"]/following-sibling::td',
                                                      'HairColor': '$bio//th[text()="Hair '
                                                                   'color:"]/following-sibling::td',
                                                      'Ethnicity': '$bio//th[text()="Ethnicity:"]/following-sibling::td',
                                                      'Height': {'selector': '$bio//th[text()="Height:"]/following-sibling::td',
                                                                 'postProcess': [{'replace': [{'regex': '^(\\d)[.,](\\d{2})\\D.*$',
                                                                                               'with': '$1$2'},
                                                                                              {'regex': '^(\\d+).*',
                                                                                               'with': '$1'}]}]},
                                                      'Weight': {'selector': '$bio//th[text()="Weight:"]/following-sibling::td',
                                                                 'postProcess': [{'replace': [{'regex': '^(\\d+).*',
                                                                                               'with': '$1'}]}]},
                                                      'Aliases': '$bio//th[text()="Alias(es):"]/following-sibling::td',
                                                      'URLs': '//meta[@property="og:url"]/@content',
                                                      'Images': {'selector': '//td[@class="infobox-image"]//img[not(contains(@src, '
                                                                             '"Photo_needed"))]/@src',
                                                                 'postProcess': [{'replace': [{'regex': '/thumb/',
                                                                                               'with': '/'},
                                                                                              {'regex': '/\\d+px.*$',
                                                                                               'with': ''}]}]}}}},
 'jsonScrapers': {},
 'driver': {'useSurf': 'true'}}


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

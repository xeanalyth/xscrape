#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for ModelMayhem.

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
SITE = 'modelmayhem'
SPEC = {'name': 'ModelMayhem',
 'actions': {'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['www.modelmayhem.com'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'performerScraper': {'performer': {'Name': '//span[@id="user_name"]',
                                                      'Gender': {'selector': '//span[@id="user_type"]/a/text()',
                                                                 'postProcess': [{'map': {'Female Model': 'female',
                                                                                          'Male Model': 'male'}}]},
                                                      'Ethnicity': '//div[@class="field-name"][contains(text(), '
                                                                   '"Ethnicity:")]/../div[@class="field-data"]/text()',
                                                      'EyeColor': '//div[@class="field-name"][contains(text(), '
                                                                  '"Eye '
                                                                  'Color:")]/../div[contains(@class,"field-data")]/text()',
                                                      'Height': {'selector': '//div[@class="field-name"][contains(text(), '
                                                                             '"Height:")]/../div[contains(@class,"field-data")]/@metric',
                                                                 'postProcess': [{'replace': [{'regex': ' '
                                                                                                        'cm$',
                                                                                               'with': ''}]}]},
                                                      'Measurements': {'selector': '//div[@class="field-name"][contains(text(), '
                                                                                   '"Bust:")]/../div[contains(@class,"field-data")]/@us '
                                                                                   '| '
                                                                                   '//div[@class="field-name"][contains(text(), '
                                                                                   '"Cup:")]/../div[contains(@class,"field-data")]/text() '
                                                                                   '| '
                                                                                   '//div[@class="field-name"][contains(text(), '
                                                                                   '"Waist:")]/../div[contains(@class,"field-data")]/@us '
                                                                                   '| '
                                                                                   '//div[@class="field-name"][contains(text(), '
                                                                                   '"Hips:")]/../div[contains(@class,"field-data")]/@us',
                                                                       'concat': ' ',
                                                                       'postProcess': [{'replace': [{'regex': '"',
                                                                                                     'with': ''},
                                                                                                    {'regex': '(\\S+) '
                                                                                                              '([A-Z]+) '
                                                                                                              '(.+)',
                                                                                                     'with': '$1$2 '
                                                                                                             '$3'},
                                                                                                    {'regex': '\\s',
                                                                                                     'with': '-'},
                                                                                                    {'regex': '^\\d+$',
                                                                                                     'with': ''}]}]},
                                                      'Tattoos': '//div[@class="field-name"][contains(text(), '
                                                                 '"Tattoos:")]/../div[contains(@class,"field-data")]/text()',
                                                      'Piercings': '//div[@class="field-name"][contains(text(), '
                                                                   '"Piercings:")]/../div[contains(@class,"field-data")]/text()',
                                                      'HairColor': '//div[@class="field-name"][contains(text(), '
                                                                   '"Hair '
                                                                   'Color:")]/../div[contains(@class,"field-data")]/text()',
                                                      'Weight': {'selector': '//div[@class="field-name"][contains(text(), '
                                                                             '"Weight:")]/../div[contains(@class,"field-data")]/text()',
                                                                 'postProcess': [{'replace': [{'regex': ' '
                                                                                                        'kg$',
                                                                                               'with': ''}]}]},
                                                      'Image': '//div[@class="avatar-image-container"]/a/img/@data-src'}}},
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

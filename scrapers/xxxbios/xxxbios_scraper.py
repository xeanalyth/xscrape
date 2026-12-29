#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for XXXBios.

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
SITE = 'xxxbios'
SPEC = {'name': 'XXXBios',
 'actions': {'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['xxxbios.com'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'performerScraper': {'performer': {'Name': '//div[@class="clearfix '
                                                              'entry-content"]/h2[1]',
                                                      'Birthdate': {'selector': '//strong[text()="Date '
                                                                                'of '
                                                                                'Birth:"]/../text()',
                                                                    'postProcess': [{'replace': [{'regex': '(st|nd|rd|th),',
                                                                                                  'with': ''}]},
                                                                                    {'parseDate': 'January '
                                                                                                  '2 '
                                                                                                  '2006'}]},
                                                      'Country': {'selector': '//strong[text()="Home '
                                                                              'Town :"]/../text()',
                                                                  'postProcess': [{'replace': [{'regex': '.+\\((.+)\\)',
                                                                                                'with': '$1'}]}]},
                                                      'Measurements': {'selector': '//strong[text()="Measurements '
                                                                                   ':"]/../text()',
                                                                       'postProcess': [{'replace': [{'regex': '\\s',
                                                                                                     'with': ''}]}]},
                                                      'Height': {'selector': '//strong[contains(text(),"Height")]/../text()',
                                                                 'postProcess': [{'replace': [{'regex': '.+\\((\\d+)\\.(\\d+)+m\\)',
                                                                                               'with': '$1$2'}]}]},
                                                      'HairColor': '//strong[text()="Hair Colour '
                                                                   ':"]/../text()',
                                                      'EyeColor': '//strong[text()="Eye Colour '
                                                                  ':"]/../text()',
                                                      'Tattoos': '//strong[contains(text(),"Tattoos")]/../text()',
                                                      'Piercings': '//strong[contains(text(),"Piercings")]/../text()',
                                                      'CareerLength': {'selector': '//strong[contains(text(),"Years '
                                                                                   'Active")]/../text()',
                                                                       'postProcess': [{'replace': [{'regex': '(\\d{4}) '
                                                                                                              '– '
                                                                                                              '(\\d{4}).+,.+',
                                                                                                     'with': '$1-$2'}]}]},
                                                      'Image': {'selector': '//img[@fetchpriority="high"]/@src',
                                                                'postProcess': [{'replace': [{'regex': '^',
                                                                                              'with': 'https://xxxbios.com'}]}]}}}},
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

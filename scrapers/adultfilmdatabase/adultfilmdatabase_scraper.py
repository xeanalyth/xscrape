#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AdultFilmDatabase.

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
SITE = 'adultfilmdatabase'
SPEC = {'name': 'AdultFilmDatabase',
 'actions': {'groupByURL': [{'action': 'scrapeXPath',
                             'url': ['adultfilmdatabase.com/video/'],
                             'scraper': 'groupScraper'}]},
 'xPathScrapers': {'groupScraper': {'group': {'Name': '//h1',
                                              'Duration': {'selector': '//span[@itemprop="duration"]/text()',
                                                           'postProcess': [{'replace': [{'regex': '^Runtime: ',
                                                                                         'with': ''}]}]},
                                              'Date': {'selector': '//div[@class="w3-container '
                                                                   'w3-padding"]/text()[3]',
                                                       'postProcess': [{'replace': [{'regex': '\\(|\\)',
                                                                                     'with': ''}]}]},
                                              'Director': '//span[@itemprop="director"]/a/span/text()',
                                              'Synopsis': '//p[@itemprop="description"]/text()',
                                              'URLs': {'selector': '//div[@class="w3-container"]//a[@target="_blank"][@rel="nofollow"]/@href',
                                                       'postProcess': [{'replace': [{'regex': '\\?(refId|partner_id)=.+',
                                                                                     'with': ''}]}]},
                                              'Studio': {'Name': '//a[contains(@href,"/studio")]/text()'},
                                              'Tags': {'Name': '//p/a[contains(@href,"/browse.cfm")]/span/text()'},
                                              'FrontImage': {'selector': '//img[@itemprop="image"]/@src',
                                                             'postProcess': [{'replace': [{'regex': '^',
                                                                                           'with': 'https://www.adultfilmdatabase.com'}]}]},
                                              'BackImage': {'selector': '//img[@title][2]/@src',
                                                            'postProcess': [{'replace': [{'regex': '^',
                                                                                          'with': 'https://www.adultfilmdatabase.com'}]}]}}}},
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

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for vTubie.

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
SITE = 'vtubie'
SPEC = {'name': 'vTubie',
 'actions': {'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['vtubie.com'],
                                 'scraper': 'performerScraper'}],
             'performerByName': {'action': 'scrapeXPath',
                                 'queryURL': 'https://vtubie.com/wp-admin/admin-ajax.php?s={}&action=ma_s_ajax',
                                 'scraper': 'performerSearch'},
             'performerByFragment': []},
 'xPathScrapers': {'performerSearch': {'performer': {'Name': '//div[div/text()="VTubers"]/following-sibling::a/@title',
                                                     'URLs': '//div[div/text()="VTubers"]/following-sibling::a/@href',
                                                     'Image': {'selector': '//div[div/text()="VTubers"]/following-sibling::a//div[@class="ma-s-ajax-result-item-image"]/@style',
                                                               'postProcess': [{'replace': [{'regex': '^background\\-image:url\\((.*)\\);$',
                                                                                             'with': '$1'}]}]}}},
                   'performerScraper': {'performer': {'Name': '//meta[@property="og:title"]/@content',
                                                      'Aliases': {'selector': '//div[@class="ma-section-content '
                                                                              'ma-aname-content"]//a/text()',
                                                                  'concat': ', '},
                                                      'URLs': {'selector': '//a[@class="ma-pag-next"]/@href',
                                                               'postProcess': [{'replace': [{'regex': '\\?pg=\\d',
                                                                                             'with': None}]}]},
                                                      'Gender': '//div[@class="ma-section-title" '
                                                                'and '
                                                                'span/text()="Gender"]/following-sibling::div[1]//a/text()',
                                                      'Twitter': '//div[@class="ma-section-title" '
                                                                 'and text()="Twitter '
                                                                 '"]/following-sibling::div[1]//a/@href',
                                                      'Tags': {'Name': '//div[@class="ma-section-title" '
                                                                       'and text()="Type '
                                                                       '"]/following-sibling::div[1]//a/text() '
                                                                       '| '
                                                                       '//div[@class="ma-section-title" '
                                                                       'and '
                                                                       'text()="Group"]/following-sibling::div[1]//a/text()'},
                                                      'CareerLength': {'selector': '//div[@class="ma-section-title" '
                                                                                   'and '
                                                                                   'text()="Debut '
                                                                                   '"]/following-sibling::div[1]/div/text()',
                                                                       'postProcess': [{'replace': [{'regex': '.*(\\d{4}).*',
                                                                                                     'with': '$1-'}]}]},
                                                      'Image': '//link[@rel="image_src"]/@href'}}},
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

#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for CuckoldWish.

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
SITE = 'cuckoldwish'
SPEC = {'name': 'CuckoldWish',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['cuckoldwish.com/videos/'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'sceneScraper': {'common': {'$tags': '//div[@class="video__rowWrapper '
                                                        'bottom-margin-10"]//a[starts-with(@href, '
                                                        '"https://cuckoldwish.com/tags/")]',
                                               '$channels': '//div[@class="video__rowWrapper"]//a[starts-with(@href, '
                                                            '"https://cuckoldwish.com/channels/")]',
                                               '$models': '//div[@class="video__rowWrapper '
                                                          'bottom-margin-10"]//a[starts-with(@href, '
                                                          '"https://cuckoldwish.com/models/")]'},
                                    'scene': {'Title': '//h1[@class="videos__title"]',
                                              'Details': '//div[@class="video__filmDescription"]',
                                              'Date': {'selector': '//span[@class="videos__date"]/text()',
                                                       'postProcess': [{'replace': [{'regex': 'st|nd|rd|th',
                                                                                     'with': None}]},
                                                                       {'parseDate': '2 Jan '
                                                                                     '2006'}]},
                                              'Image': {'selector': '//meta[@property="og:image"]/@content'},
                                              'Studio': {'Name': {'fixed': 'Cuckoldwish'}},
                                              'Tags': {'Name': {'selector': '$tags | $channels',
                                                                'postProcess': [{'replace': [{'regex': ',',
                                                                                              'with': None}]}]}},
                                              'Performers': {'Name': '$models/text()',
                                                             'URLs': '$models/@href'}}}},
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

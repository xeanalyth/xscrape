#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for ENFHub.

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
SITE = 'enfhub'
SPEC = {'name': 'ENFHub',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['enfhub.com/20'],
                             'scraper': 'sceneScraper'}],
             'sceneByName': {'action': 'scrapeXPath',
                             'queryURL': 'https://enfhub.com/search?query={}',
                             'scraper': 'searchScraper'},
             'sceneByFragment': [],
             'sceneByQueryFragment': {'action': 'scrapeXPath',
                                      'queryURL': '{url}',
                                      'scraper': 'sceneScraper'}},
 'xPathScrapers': {'searchScraper': {'common': {'$row': '//div[contains(@class,"group flex min-w-0 '
                                                        'gap-4")]'},
                                     'scene': {'Title': '$row//h3',
                                               'URLs': {'selector': '$row/a/@href',
                                                        'postProcess': [{'replace': [{'regex': '^/',
                                                                                      'with': 'https://enfhub.com/'}]}]},
                                               'Image': '$row//img/@src'}},
                   'sceneScraper': {'scene': {'Title': '//h1',
                                              'Details': '//p[contains(@class,"whitespace-pre-wrap")]',
                                              'Image': '//meta[@property="og:image"]/@content',
                                              'URLs': '//meta[@property="og:url"]/@content',
                                              'Tags': {'Name': '//div[contains(@class,"flex '
                                                               'flex-wrap gap-2 '
                                                               'mt-2")]/a[contains(@href,"/tags/")]'},
                                              'Date': {'selector': '//script[@type="application/ld+json"][contains(.,"uploadDate")]',
                                                       'postProcess': [{'replace': [{'regex': '^[\\s\\S]*"uploadDate":"(\\d{4}-\\d{2}-\\d{2})[\\s\\S]*',
                                                                                     'with': '$1'}]},
                                                                       {'parseDate': '2006-01-02'}]}}}},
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

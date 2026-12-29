#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Slim4k.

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
SITE = 'slim4k'
SPEC = {'name': 'Slim4k',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['slim4k.com/videos'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'performerByURL': [{'action': 'scrapeXPath',
                                 'url': ['slim4k.com/models'],
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': "//meta[@property='og:title']/@content",
                                              'Details': "//div[contains(.,'Description')]/em",
                                              'Image': "//meta[@property='og:image']/@content",
                                              'Studio': {'Name': "//div[contains(.,'Site')]/a"},
                                              'Tags': {'Name': "//div[contains(.,'Categories')]/a "
                                                               "| //div[contains(.,'Tags')]/a"},
                                              'Performers': {'Name': "//div[contains(.,'Models')]/a"}}},
                   'performerScraper': {'performer': {'Name': {'selector': '//h2'},
                                                      'Gender': {'fixed': 'Female'},
                                                      'Image': {'selector': "//div[@class='block-model']//img/@src"},
                                                      'EyeColor': {'selector': "//span[contains(text(),'Eye "
                                                                               "Color:')]/following-sibling::text()"},
                                                      'HairColor': {'selector': "//span[contains(text(),'Hair "
                                                                                "Color:')]/following-sibling::text()"},
                                                      'Height': "//li[contains(.,'Height')]/span",
                                                      'Weight': "//li[contains(.,'Weight')]/span",
                                                      'Measurements': "//li[contains(.,'Parameters')]/span",
                                                      'Details': "//div[@class='desc']"}}},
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

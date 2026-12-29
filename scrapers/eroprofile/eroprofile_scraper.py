#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for EroProfile.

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
SITE = 'eroprofile'
SPEC = {'name': 'EroProfile',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['eroprofile.com/m/videos/view/',
                                     'm.eroprofile.com/p/videos/view/'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': '//h1[contains(@class,"cap-multi-line")] | '
                                                       '//div[@class="pageTitle"]',
                                              'URLs': {'selector': '//link[@rel="canonical"]/@href',
                                                       'postProcess': [{'replace': [{'regex': '\\?lang=.*$',
                                                                                     'with': ''}]}]},
                                              'Details': '//h1[contains(@class,"cap-multi-line")]/following-sibling::div[contains(@class,"box-cnt")]/text() '
                                                         '| '
                                                         '//th[contains(.,"Description:")]/following-sibling::td',
                                              'Date': {'selector': '//td[contains(@class,"pr-s") '
                                                                   'and contains(.,"Upload '
                                                                   'date")]/following-sibling::td/text() '
                                                                   '| '
                                                                   '//th[contains(.,"Uploaded:")]/following-sibling::td',
                                                       'postProcess': [{'parseDate': '2 January '
                                                                                     '2006'}]},
                                              'Tags': {'Name': '//td[contains(@class,"pr-s") and '
                                                               'contains(.,"Niche")]/following-sibling::td/a '
                                                               '| '
                                                               '//th[contains(.,"Niche:")]/following-sibling::td/a'},
                                              'Image': '//video[@id="vidVideoViewPlayer"]/@poster '
                                                       '| //video[@id="vidPlayer"]/@poster'}}},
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

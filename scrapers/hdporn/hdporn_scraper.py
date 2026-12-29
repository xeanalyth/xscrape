#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for HDPorn.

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
SITE = 'hdporn'
SPEC = {'name': 'HDPorn',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['/hdporn.com', '.hdporn.com'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': '//h1',
                                              'Details': '//span[@class="desc"]/p',
                                              'Performers': {'Name': '//li/span/a'},
                                              'Image': {'selector': '//div[@class="video_image"]/@style',
                                                        'postProcess': [{'replace': [{'regex': "^.+?url\\('([^']+).+",
                                                                                      'with': '$1'},
                                                                                     {'regex': '^/web/(\\d+im_/https?:.+)$',
                                                                                      'with': 'http://web.archive.org/web/$1'},
                                                                                     {'regex': '^/',
                                                                                      'with': 'http://hdporn.com/'}]}]},
                                              'Tags': {'Name': '//div[@class="tagLinks"]/span/a'},
                                              'Studio': {'Name': {'fixed': 'HD Porn'}}}}},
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

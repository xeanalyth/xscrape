#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Teen Dreams.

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
SITE = 'teendreams'
SPEC = {'name': 'Teen Dreams',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['teendreams.com/t4/trailers/', 'teen-depot.com/t4/trailers/'],
                             'scraper': 'teendreams'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'galleryByURL': [{'action': 'scrapeXPath',
                               'url': ['teendreams.com/t4/scenes/', 'teen-depot.com/t4/scenes/'],
                               'scraper': 'teendreams'}],
             'galleryByFragment': []},
 'xPathScrapers': {'teendreams': {'common': {'$image': '//img[contains(@class, "update_thumb")]'},
                                  'scene': {'Title': "//meta[@property='og:title']/@content",
                                            'Details': '//p[@class="description" and '
                                                       'not(contains(.,"Deprecated"))]',
                                            'URL': '//link[@rel="canonical"]/@href',
                                            'Date': {'selector': '//div[@class="content-date"]',
                                                     'postProcess': [{'replace': [{'regex': 'Released: ',
                                                                                   'with': ''}]}]},
                                            'Image': {'selector': '//base/@href | '
                                                                  '//script[contains(text(), '
                                                                  '"video_content")]',
                                                      'concat': '__SEP__',
                                                      'postProcess': [{'replace': [{'regex': '(https://[^/]+).*poster="([^"]+).*',
                                                                                    'with': '$1$2'},
                                                                                   {'regex': '-[1-4]x\\.',
                                                                                    'with': '-full.'}]}]},
                                            'Studio': {'Name': '//meta[@name="author"]/@content'},
                                            'Performers': {'Name': {'selector': '//h3[@class="item-name"]/span',
                                                                    'split': '&'}}},
                                  'gallery': {'Title': "//meta[@property='og:title']/@content",
                                              'Details': '//p[@class="description" and '
                                                         'not(contains(.,"Deprecated"))]',
                                              'URL': '//link[@rel="canonical"]/@href',
                                              'Date': {'selector': '//div[@class="content-date"]',
                                                       'postProcess': [{'replace': [{'regex': 'Released: ',
                                                                                     'with': ''}]}]},
                                              'Studio': {'Name': '//meta[@name="author"]/@content'},
                                              'Performers': {'Name': {'selector': '//h3[@class="item-name"]/span',
                                                                      'split': '&'}}}}},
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

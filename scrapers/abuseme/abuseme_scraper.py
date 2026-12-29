#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AbuseMe.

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
SITE = 'abuseme'
SPEC = {'name': 'AbuseMe',
 'actions': {'sceneByURL': [{'action': 'scrapeJson',
                             'url': ['abuseme.net/'],
                             'queryURL': '{url}',
                             'queryURLReplace': {'url': [{'regex': 'https?://(?:www\\.)?abuseme\\.net/([^/?#]+).*',
                                                          'with': 'https://abuseme.net/wp-json/wp/v2/posts?slug=${1}&_embed'}]},
                             'scraper': 'sceneScraper'},
                            {'action': 'scrapeXPath',
                             'url': ['abuseme.com/video'],
                             'scraper': 'archivedSceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': []},
 'xPathScrapers': {'archivedSceneScraper': {'scene': {'Title': '//h1[@class="shoot-title"]',
                                                      'Date': {'selector': '//div[@class="playerHdr_rgt"]/text()',
                                                               'postProcess': [{'replace': [{'regex': '(\\w+:\\s)(.+)',
                                                                                             'with': '$2'}]},
                                                                               {'parseDate': 'Jan '
                                                                                             '2, '
                                                                                             '2006'}]},
                                                      'Details': '//div[@class="playerTxt"]',
                                                      'Tags': {'Name': {'selector': '//meta[@http-equiv="keywords"]/@content',
                                                                        'postProcess': [{'replace': [{'regex': ', '
                                                                                                               'abuse '
                                                                                                               '?me(\\.com)?',
                                                                                                      'with': ''},
                                                                                                     {'regex': ', ',
                                                                                                      'with': ','}]}],
                                                                        'split': ','}},
                                                      'Performers': {'Name': {'selector': '//script[contains(.,"bbGaParams.shootModels")]/text()',
                                                                              'postProcess': [{'replace': [{'regex': '.+\\[(".+").\\].+',
                                                                                                            'with': '$1'},
                                                                                                           {'regex': '("\\d+\\s:\\s)([^"]+)(")',
                                                                                                            'with': '$2'}]}],
                                                                              'split': ','}},
                                                      'Studio': {'Name': {'selector': '//h1[@class="shoot-title"]',
                                                                          'postProcess': [{'replace': [{'regex': '.+',
                                                                                                        'with': 'Abuse '
                                                                                                                'Me'}]}]}},
                                                      'Image': {'selector': '//img[@class="playerPic"]/@src',
                                                                'postProcess': [{'replace': [{'regex': '^//',
                                                                                              'with': 'https://'}]}]}}}},
 'jsonScrapers': {'sceneScraper': {'scene': {'Title': '0.title.rendered',
                                             'URLs': '0.link',
                                             'Details': '0.meta.description',
                                             'Date': {'selector': '0.date',
                                                      'postProcess': [{'parseDate': '2006-01-02T15:04:05'}]},
                                             'Studio': {'Name': {'selector': '0.type',
                                                                 'postProcess': [{'map': {'post': 'Abuse '
                                                                                                  'Me'}}]}},
                                             'Performers': {'Name': '0._embedded.wp:term.@flatten.#(taxonomy=="post_tag")#.name'},
                                             'Image': '0._embedded.wp:featuredmedia.0.source_url'}}},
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

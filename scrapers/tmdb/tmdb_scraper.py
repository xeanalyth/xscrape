#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for TheMovieDB.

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
SITE = 'tmdb'
SPEC = {'name': 'TheMovieDB',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['themoviedb.org'],
                             'scraper': 'sceneScraper'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'groupByURL': [{'action': 'scrapeXPath',
                             'url': ['themoviedb.org'],
                             'scraper': 'movieScraper'}]},
 'xPathScrapers': {'movieScraper': {'group': {'Name': '(//h2/a)[1]',
                                              'Director': {'selector': "//div[@class='header_info']/ol[@class='people "
                                                                       "no_image']/li[@class='profile'][p[@class='character'][contains(., "
                                                                       "'Director')]]/p[1]/a",
                                                           'concat': ', '},
                                              'Duration': {'selector': "//span[@class='runtime']",
                                                           'postProcess': [{'replace': [{'regex': 'h ',
                                                                                         'with': ':'},
                                                                                        {'regex': 'm',
                                                                                         'with': ':00'}]}]},
                                              'Studio': {'Name': '//a[@label="Studio"]'},
                                              'Date': {'selector': "//span[@class='release']",
                                                       'postProcess': [{'replace': [{'regex': '\\s*\\(.*$',
                                                                                     'with': None}]},
                                                                       {'parseDate': '01/02/2006'}]},
                                              'Synopsis': "//div[@class='header_info']/div[@class='overview']/p",
                                              'URLs': "//meta[@property='og:url']/@content",
                                              'FrontImage': {'selector': '(//img[contains(@class, '
                                                                         "'poster')]/@src)[1]",
                                                             'postProcess': [{'replace': [{'regex': 'w300',
                                                                                           'with': 'w600'}]},
                                                                             {'replace': [{'regex': 'h450',
                                                                                           'with': 'h900'}]}]}}},
                   'sceneScraper': {'scene': {'Title': '(//h2/a)[1]',
                                              'Details': "//div[@class='header_info']/div[@class='overview']/p",
                                              'Director': {'selector': "//div[@class='header_info']/ol[@class='people "
                                                                       "no_image']/li[@class='profile'][p[@class='character'][contains(., "
                                                                       "'Director')]]/p[1]/a",
                                                           'concat': ', '},
                                              'Date': {'selector': "//span[@class='release']",
                                                       'postProcess': [{'replace': [{'regex': '\\s*\\(.*$',
                                                                                     'with': None}]},
                                                                       {'parseDate': '01/02/2006'}]},
                                              'Image': {'selector': '(//img[contains(@class, '
                                                                    "'poster')]/@src)[1]",
                                                        'postProcess': [{'replace': [{'regex': 'w300',
                                                                                      'with': 'w600'}]},
                                                                        {'replace': [{'regex': 'h450',
                                                                                      'with': 'h900'}]}]},
                                              'Studio': {'Name': '//a[@label="Studio"]'},
                                              'Performers': {'Name': "//ol[@class='people "
                                                                     "scroller']/li[@class='card']/p[1]"},
                                              'URLs': "//meta[@property='og:url']/@content"}}},
 'jsonScrapers': {},
 'driver': {'headers': [{'Key': 'User-Agent', 'Value': 'stash-scraper/1.0.0'}],
            'cookies': [{'CookieURL': 'https://www.themoviedb.org',
                         'Cookies': [{'Name': 'preferences',
                                      'Domain': 'www.themoviedb.org',
                                      'Value': '%7B%22adult%22%3Atrue%2C%22i18n_fallback_language%22%3A%22en-US%22%2C%22locale%22%3A%22en-US%22%2C%22country_code%22%3A%22US%22%2C%22timezone%22%3A%22America%2FPacific%22%7D',
                                      'Path': '/'}]}]}}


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

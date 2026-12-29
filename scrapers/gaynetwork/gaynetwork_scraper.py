#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for GayNetwork.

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
SITE = 'gaynetwork'
SPEC = {'name': 'GayNetwork',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'scraper': 'sceneScraper',
                             'url': ['alphamales.com/en/videos/detail/',
                                     'andolinixxl.com/en/videos/detail/',
                                     'attackboys.com/en/videos/detail/',
                                     'berryboys.fr/en/videos/detail/',
                                     'bolatino.com/en/videos/detail/',
                                     'bravofucker.com/en/videos/detail/',
                                     'brett-tyler.com/en/videos/detail/',
                                     'bulldogxxx.com/en/videos/detail/',
                                     'cadinot.fr/en/videos/detail/',
                                     'cazzofilm.com/en/videos/detail/',
                                     'citebeur.com/en/videos/detail/',
                                     'clairprod.com/en/videos/detail/',
                                     'cocksuckerprod.com/en/videos/detail/',
                                     'crunchboy.com/en/videos/detail/',
                                     'darkcruising.com/en/videos/detail/',
                                     'enzorimenez.com/en/videos/detail/',
                                     'eurocreme.com/en/videos/detail/',
                                     'frenchporn.fr/en/videos/detail/',
                                     'gayarabclub.com/en/videos/detail/',
                                     'gayfrenchkiss.fr/en/videos/detail/',
                                     'gaynetwork.com/en/videos/detail/',
                                     'hardkinks.com/en/videos/detail/',
                                     'harlemsex.com/en/videos/detail/',
                                     'hotcast.fr/en/videos/detail/',
                                     'jessroyan.com/en/videos/detail/',
                                     'jnrc.fr/en/videos/detail/',
                                     'kinkytwink.com/en/videos/detail/',
                                     'mackstudio.com/en/videos/detail/',
                                     'maxence-angel.com/en/videos/detail/',
                                     'menoboy.com/en/videos/detail/',
                                     'mika-ayden.com/en/videos/detail/',
                                     'militarygayxxx.com/en/videos/detail/',
                                     'mistermale.com/en/videos/detail/',
                                     'philippwants.com/en/videos/detail/',
                                     'rawfuck.com/en/videos/detail/',
                                     'sketboy.com/en/videos/detail/',
                                     'universblack.com/en/videos/detail/',
                                     'viktor-rom.com/en/videos/detail/',
                                     'vintagegaymovies.com/en/videos/detail/',
                                     'wantonboy.com/en/videos/detail/',
                                     'wurstfilm.com/en/videos/detail/']}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'groupByURL': [{'action': 'scrapeXPath',
                             'scraper': 'movieScraper',
                             'url': ['alphamales.com/en/dvd/detail/',
                                     'andolinixxl.com/en/dvd/detail/',
                                     'attackboys.com/en/dvd/detail/',
                                     'berryboys.fr/en/dvd/detail/',
                                     'bolatino.com/en/dvd/detail/',
                                     'bravofucker.com/en/dvd/detail/',
                                     'brett-tyler.com/en/dvd/detail/',
                                     'bulldogxxx.com/en/dvd/detail/',
                                     'cadinot.fr/en/dvd/detail/',
                                     'cazzofilm.com/en/dvd/detail/',
                                     'citebeur.com/en/dvd/detail/',
                                     'clairprod.com/en/dvd/detail/',
                                     'cocksuckerprod.com/en/dvd/detail/',
                                     'crunchboy.com/en/dvd/detail/',
                                     'darkcruising.com/en/dvd/detail/',
                                     'enzorimenez.com/en/dvd/detail/',
                                     'eurocreme.com/en/dvd/detail/',
                                     'frenchporn.fr/en/dvd/detail/',
                                     'gayarabclub.com/en/dvd/detail/',
                                     'gayfrenchkiss.fr/en/dvd/detail/',
                                     'gaynetwork.com/en/dvd/detail/',
                                     'hardkinks.com/en/dvd/detail/',
                                     'harlemsex.com/en/dvd/detail/',
                                     'hotcast.fr/en/dvd/detail/',
                                     'jessroyan.com/en/dvd/detail/',
                                     'jnrc.fr/en/dvd/detail/',
                                     'kinkytwink.com/en/dvd/detail/',
                                     'mackstudio.com/en/dvd/detail/',
                                     'maxence-angel.com/en/dvd/detail/',
                                     'menoboy.com/en/dvd/detail/',
                                     'mika-ayden.com/en/dvd/detail/',
                                     'militarygayxxx.com/en/dvd/detail/',
                                     'mistermale.com/en/dvd/detail/',
                                     'philippwants.com/en/dvd/detail/',
                                     'rawfuck.com/en/dvd/detail/',
                                     'sketboy.com/en/dvd/detail/',
                                     'universblack.com/en/dvd/detail/',
                                     'viktor-rom.com/en/dvd/detail/',
                                     'vintagegaymovies.com/en/dvd/detail/',
                                     'wurstfilm.com/en/dvd/detail/']}]},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': '//h1',
                                              'Details': '//p[contains(@class, "my-text")]',
                                              'URLs': '//link[@rel="alternate" and '
                                                      '@hreflang="en"]/@href',
                                              'Date': {'selector': '//script[@type="application/ld+json"]/text()',
                                                       'postProcess': [{'replace': [{'regex': '.*"datePublished"\\s*:\\s*"([^"]+)".*',
                                                                                     'with': '$1'}]}]},
                                              'Image': {'selector': '//script[@type="application/ld+json"]/text()',
                                                        'postProcess': [{'replace': [{'regex': '.*"thumbnailUrl"\\s*:\\s*"([^"]+)".*',
                                                                                      'with': '$1'}]}]},
                                              'Studio': {'Name': '//*[i[contains(@class, '
                                                                 '"fa-video")]]/span'},
                                              'Groups': {'Name': {'selector': '//div[@class="row '
                                                                              'mb-4 '
                                                                              'px-0"]//h3[i[contains(@class, '
                                                                              '"fa-scrubber")]]',
                                                                  'postProcess': [{'replace': [{'regex': 'DVD:\\s*',
                                                                                                'with': None}]}]},
                                                         'URLs': {'selector': '//div[@class="row '
                                                                              'mb-4 '
                                                                              'px-0"]//a[h3[i[contains(@class, '
                                                                              '"fa-scrubber")]]]/@href '
                                                                              '| '
                                                                              '//link[//div[@class="row '
                                                                              'mb-4 '
                                                                              'px-0"]//a[h3[i[contains(@class, '
                                                                              '"fa-scrubber")]]]/@href '
                                                                              'and '
                                                                              '@rel="alternate" '
                                                                              'and '
                                                                              '@hreflang="en"]/@href',
                                                                  'concat': '__SEPARATOR__',
                                                                  'postProcess': [{'replace': [{'regex': '(.*)__SEPARATOR__(https:\\/\\/[^\\/]*)\\/.*',
                                                                                                'with': '$2$1'}]}]},
                                                         'FrontImage': {'selector': '//div[@class="row '
                                                                                    'mb-4 '
                                                                                    'px-0"]//a[h3[i[contains(@class, '
                                                                                    '"fa-scrubber")]]]/@href '
                                                                                    '| '
                                                                                    '//link[//div[@class="row '
                                                                                    'mb-4 '
                                                                                    'px-0"]//a[h3[i[contains(@class, '
                                                                                    '"fa-scrubber")]]]/@href '
                                                                                    'and '
                                                                                    '@rel="alternate" '
                                                                                    'and '
                                                                                    '@hreflang="en"]/@href',
                                                                        'concat': '__SEPARATOR__',
                                                                        'postProcess': [{'replace': [{'regex': '(.*)__SEPARATOR__(https:\\/\\/[^\\/]*)\\/.*',
                                                                                                      'with': '$2$1'}]},
                                                                                        {'subScraper': '//div[@class="col-sm-8 '
                                                                                                       'col-lg-3 '
                                                                                                       'pt-4 '
                                                                                                       'px-0 '
                                                                                                       'px-lg-2 '
                                                                                                       'align-items-center"]//img/@src'}]}},
                                              'Performers': {'Name': '//div[contains(@class, "row '
                                                                     'd-flex '
                                                                     'justify-content-center '
                                                                     'text-light")]/a//img/@alt'},
                                              'Tags': {'Name': '//div[@class="row mb-4 '
                                                               'px-0"]//h3[not(i)]'}}},
                   'movieScraper': {'group': {'Name': {'selector': '//script[@type="application/ld+json"]/text()',
                                                       'postProcess': [{'replace': [{'regex': '.*?"name"\\s*:\\s*"([^"]+)".*',
                                                                                     'with': '$1'}]}]},
                                              'URLs': '//link[@rel="alternate" and '
                                                      '@hreflang="en"]/@href',
                                              'Synopsis': '//div[@class="mb-2 bg-light p-3 my-3 '
                                                          'text-justify my-text psm-rounded"]',
                                              'FrontImage': '//div[@class="col-sm-8 col-lg-3 pt-4 '
                                                            'px-0 px-lg-2 '
                                                            'align-items-center"]//img/@src',
                                              'Date': {'selector': '//script[@type="application/ld+json"]/text()',
                                                       'postProcess': [{'replace': [{'regex': '.*"datePublished"\\s*:\\s*"([^"]+)".*',
                                                                                     'with': '$1'}]}]}}}},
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

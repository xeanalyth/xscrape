#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AdultEmpireCash.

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
SITE = 'adultempirecash'
SPEC = {'name': 'AdultEmpireCash',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'scraper': 'sceneScraper',
                             'url': ['18lust.com/',
                                     'blackmassivecocks.com/',
                                     'braziliantransgirls.com/',
                                     'bruthasinc.com/',
                                     'concoxxxion.com/',
                                     'elegantangel.com/',
                                     'evasiveangles.com/',
                                     'forbiddenfruitsfilms.com/',
                                     'helixstudios.com/',
                                     'hornyhousehold.com/',
                                     'jayspov.net/',
                                     'jodiwest.com/',
                                     'jonathanjordanxxx.com/',
                                     'kingsoffetish.com/',
                                     'latinoguysporn.com/',
                                     'lewood.com/',
                                     'only3x.com/',
                                     'reaganfoxx.com/',
                                     'rodneymoorestore.com',
                                     'sinematica.com/',
                                     'spankmonster.com/',
                                     'starstroker.com/',
                                     'stephousexxx.com/',
                                     'store.evilangel.com/',
                                     'store.evilangelvideo.com/',
                                     'store.freeones.com/',
                                     'store18.com/',
                                     'streaming.iafd.com/',
                                     'taboolu.com/',
                                     'thirdworldxxx.com/',
                                     'transationalfantasies.com/',
                                     'wcpclub.com/',
                                     'westcoastproductions.com/']}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'groupByURL': [{'action': 'scrapeXPath',
                             'scraper': 'movieScraper',
                             'url': ['braziliantransgirls.com/',
                                     'concoxxxion.com/',
                                     'elegantangel.com/',
                                     'forbiddenfruitsfilms.com/',
                                     'helixstudios.com/',
                                     'lewood.com/',
                                     'rodneymoorestore.com',
                                     'store.evilangel.com/',
                                     'store.evilangelvideo.com/',
                                     'store.freeones.com/',
                                     'store18.com/',
                                     'streaming.iafd.com/',
                                     'thirdworldxxx.com/',
                                     'transationalfantasies.com/',
                                     'wcpclub.com/',
                                     'westcoastproductions.com/']}]},
 'xPathScrapers': {'sceneScraper': {'scene': {'Title': '//h1[@class="description"]',
                                              'Date': {'selector': '//div[@class="release-date"][1]/text()',
                                                       'postProcess': [{'parseDate': 'Jan 02, '
                                                                                     '2006'}]},
                                              'Details': {'selector': '//div[@class="synopsis"]//text()',
                                                          'concat': '\n\n'},
                                              'Tags': {'Name': '//div[@class="tags"]/a | '
                                                               '//div[@class="categories"]/a | '
                                                               '//a[@data-label="Attribute"]'},
                                              'Performers': {'Name': '//a[@label="Clip Attribute - '
                                                                     'Performer"] | '
                                                                     '//div[@class="video-performer"]/a[not(//a[@label="Clip '
                                                                     'Attribute - Performer"])] | '
                                                                     '//div[contains(@class,"video-performer-container")]/a[@data-label="Performer" '
                                                                     'and not(//a[@label="Clip '
                                                                     'Attribute - Performer"]) and '
                                                                     'not(//div[@class="video-performer"]/a)]'},
                                              'Studio': {'Name': {'selector': '//div[@id="video-container-details"]//div[@class="studio"]/a '
                                                                              '| '
                                                                              '//div[@class="studio"]/span[not(@class)]',
                                                                  'postProcess': [{'replace': [{'regex': '^\\s+|\\s+$',
                                                                                                'with': None},
                                                                                               {'regex': '^Evil '
                                                                                                         'Angel '
                                                                                                         '-\\s+',
                                                                                                'with': None}]},
                                                                                  {'map': {'Belladonna': 'Belladonna '
                                                                                                         'Entertainment',
                                                                                           'Christoph Clark': 'Christoph '
                                                                                                              'Clark '
                                                                                                              'Online',
                                                                                           'Jay Sin': 'Jay '
                                                                                                      'Sin '
                                                                                                      'XXX',
                                                                                           'Jonni Darkko': 'Jonni '
                                                                                                           'Darkko '
                                                                                                           'XXX',
                                                                                           'Nacho Vidal': 'Nacho '
                                                                                                          'Vidal '
                                                                                                          'Hardcore',
                                                                                           'Jay Rock Clips': "Jay's "
                                                                                                             'POV',
                                                                                           'LeWood Productions': 'LeWood',
                                                                                           'LeWood Selects': 'LeWood'}},
                                                                                  {'replace': [{'regex': '\\sClips$',
                                                                                                'with': None}]}]}},
                                              'Image': {'selector': '//style[contains(.,"empire-player-video-container") '
                                                                    'and '
                                                                    'contains(.,"-custom-default.")] '
                                                                    '| '
                                                                    '//link[@rel="image_src"][not(//style[contains(.,"empire-player-video-container") '
                                                                    'and '
                                                                    'contains(.,"-custom-default.")])]/@href',
                                                        'postProcess': [{'replace': [{'regex': '(?s).*?\\.empire-player-video-container\\s*\\{[^}]*background(?:-image)?:\\s*url\\([\'"]?([^\'"\\)]+)[\'"]?\\).*',
                                                                                      'with': '$1'}]}]},
                                              'URLs': '//meta[@name="og:url"]/@content',
                                              'Groups': {'Name': '//h1[@class="description"]/following-sibling::p/a'},
                                              'Director': {'selector': '//div[@class="director"]/node()[self::a '
                                                                       'or self::text()]',
                                                           'concat': ' ',
                                                           'postProcess': [{'replace': [{'regex': '\\s{2,}',
                                                                                         'with': ' '},
                                                                                        {'regex': ' '
                                                                                                  ',',
                                                                                         'with': ','}]}]},
                                              'Code': {'selector': '//meta[@name="og:url"]/@content',
                                                       'postProcess': [{'replace': [{'regex': '^https?://[^/]+/(?:shop/)?(\\d+)/.+',
                                                                                     'with': '$1'},
                                                                                    {'regex': '^http.*',
                                                                                     'with': None}]}]}}},
                   'movieScraper': {'group': {'Name': '//h1[@class="description"]',
                                              'Date': {'selector': '//div[@class="release-date"][1]/text()',
                                                       'postProcess': [{'parseDate': 'Jan 02, '
                                                                                     '2006'}]},
                                              'Synopsis': {'selector': '//div[@class="synopsis"]//text()',
                                                           'concat': '\n\n'},
                                              'Director': {'selector': '//div[@class="director"]/node()[self::a '
                                                                       'or self::text()]',
                                                           'concat': ' ',
                                                           'postProcess': [{'replace': [{'regex': '\\s{2,}',
                                                                                         'with': ' '},
                                                                                        {'regex': ' '
                                                                                                  ',',
                                                                                         'with': ','}]}]},
                                              'Duration': {'selector': '//div[@class="release-date"][2]/text()',
                                                           'postProcess': [{'replace': [{'regex': ' '
                                                                                                  'hrs. ',
                                                                                         'with': ':'},
                                                                                        {'regex': ' '
                                                                                                  'mins.',
                                                                                         'with': ':00'}]}]},
                                              'Studio': {'Name': {'selector': '//div[@id="video-container-details"]//div[@class="studio"]/a '
                                                                              '| '
                                                                              '//div[@class="studio"]/span[not(@class)]',
                                                                  'postProcess': [{'replace': [{'regex': '^\\s+|\\s+$',
                                                                                                'with': None},
                                                                                               {'regex': '^Evil '
                                                                                                         'Angel '
                                                                                                         '-\\s+',
                                                                                                'with': None}]},
                                                                                  {'map': {'Belladonna': 'Belladonna '
                                                                                                         'Entertainment',
                                                                                           'Christoph Clark': 'Christoph '
                                                                                                              'Clark '
                                                                                                              'Online',
                                                                                           'Jay Sin': 'Jay '
                                                                                                      'Sin '
                                                                                                      'XXX',
                                                                                           'Jonni Darkko': 'Jonni '
                                                                                                           'Darkko '
                                                                                                           'XXX',
                                                                                           'Nacho Vidal': 'Nacho '
                                                                                                          'Vidal '
                                                                                                          'Hardcore',
                                                                                           'Jay Rock Clips': "Jay's "
                                                                                                             'POV',
                                                                                           'LeWood Productions': 'LeWood',
                                                                                           'LeWood Selects': 'LeWood'}},
                                                                                  {'replace': [{'regex': '\\sClips$',
                                                                                                'with': None}]}]}},
                                              'FrontImage': '//link[@rel="image_src"]/@href',
                                              'BackImage': '//div[@class="carousel-item"]/img/@data-src',
                                              'URLs': '//meta[@name="og:url"]/@content'}}},
 'jsonScrapers': {},
 'driver': {'headers': [{'Key': 'Cookie', 'Value': 'ageConfirmed=true'}]}}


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

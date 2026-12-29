#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for AdultSiteRunner.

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
SITE = 'adultsiterunner'
SPEC = {'name': 'AdultSiteRunner',
 'actions': {'sceneByURL': [{'action': 'scrapeXPath',
                             'url': ['daddycarl.com/scene/'],
                             'scraper': 'oldStyleSite'},
                            {'action': 'scrapeXPath',
                             'url': ['blackboyaddictionz.com/scene/',
                                     'blacksondaddies.com/scene/',
                                     'boundjocks.com/scene/',
                                     'boyshalfwayhouse.com/scene/',
                                     'coltstudiogroup.com/scene/',
                                     'daddyluiggi.com/scene/',
                                     'daddyraw.com/scene/',
                                     'hotoldermale.com/scene/',
                                     'monstercub.com/scene/',
                                     'myfirstdaddy.com/scene/',
                                     'mystepfucker.com/scene/',
                                     'older4me.com/scene/',
                                     'playdaddy.com/scene/',
                                     'raunchybastards.com/scene/',
                                     'stockydudes.com/scene/',
                                     'toplatindaddies.com/scene/'],
                             'scraper': 'newStyleSite'}],
             'sceneByFragment': [],
             'sceneByQueryFragment': [],
             'performerByURL': [{'action': 'scrapeXPath',
                                 'scraper': 'performerScraper',
                                 'url': ['blackboyaddictionz.com/profile/',
                                         'blacksondaddies.com/profile/',
                                         'boundjocks.com/profile/',
                                         'boyshalfwayhouse.com/profile/',
                                         'coltstudiogroup.com/profile/',
                                         'hotoldermale.com/profile/',
                                         'monstercub.com/profile/',
                                         'myfirstdaddy.com/profile/',
                                         'older4me.com/profile/',
                                         'playdaddy.com/profile/',
                                         'raunchybastards.com/profile/',
                                         'stockydudes.com/profile/',
                                         'toplatindaddies.com/profile/']}],
             'performerByFragment': []},
 'xPathScrapers': {'oldStyleSite': {'common': {'$scene': '//div[contains(@class, '
                                                         '"sceneContainer")]'},
                                    'scene': {'Title': '$scene/div[@class="sceneTitle"]',
                                              'Code': {'selector': '$scene//div[contains(@class, '
                                                                   '"sceneImgBig")]/@id',
                                                       'postProcess': [{'replace': [{'regex': '\\D*',
                                                                                     'with': '$1'}]}]},
                                              'Date': {'selector': '$scene//span[contains(@class, '
                                                                   '"sceneDetails")]',
                                                       'postProcess': [{'replace': [{'regex': '^Details:\\s*',
                                                                                     'with': ''},
                                                                                    {'regex': '^(\\w{3}\\s*\\d{1,2}),\\s*(\\d{4}).*?$',
                                                                                     'with': '$1, '
                                                                                             '$2'}]},
                                                                       {'parseDate': 'Jan 2, '
                                                                                     '2006'}]},
                                              'Studio': {'Name': {'selector': '$scene//video/@poster '
                                                                              '| '
                                                                              '$scene//div[contains(@class, '
                                                                              '"sceneImgBig")]/img/@src '
                                                                              '| '
                                                                              '//div[contains(@style, '
                                                                              '"background-image")]/@style '
                                                                              '| '
                                                                              '//*[contains(@class, '
                                                                              '"videoTrailer") or '
                                                                              'contains(@class, '
                                                                              '"bgScene")]//@srcset\n',
                                                                  'postProcess': [{'replace': [{'regex': '^(?:https:\\/\\/[\\w\\.]*?)([^.]+)\\.com.*$',
                                                                                                'with': '$1'}]},
                                                                                  {'map': {'blackboyaddictionz': 'Black '
                                                                                                                 'Boy '
                                                                                                                 'Addictionz',
                                                                                           'blacksondaddies': 'Blacks '
                                                                                                              'on '
                                                                                                              'Daddies',
                                                                                           'boundjocks': 'Bound '
                                                                                                         'Jocks',
                                                                                           'boyshalfwayhouse': 'Boys '
                                                                                                               'Halfway '
                                                                                                               'House',
                                                                                           'coltstudiogroup': 'Colt '
                                                                                                              'Studio '
                                                                                                              'Group',
                                                                                           'daddycarl': 'Daddy '
                                                                                                        'Carl',
                                                                                           'daddyluiggi': 'Daddy '
                                                                                                          'Luiggi',
                                                                                           'daddyraw': 'Daddy '
                                                                                                       'Raw',
                                                                                           'hotoldermale': 'Hot '
                                                                                                           'Older '
                                                                                                           'Male',
                                                                                           'monstercub': 'Monster '
                                                                                                         'Cub',
                                                                                           'myfirstdaddy': 'My '
                                                                                                           'First '
                                                                                                           'Daddy',
                                                                                           'mystepfucker': 'My '
                                                                                                           'Step '
                                                                                                           'Fucker',
                                                                                           'older4me': 'Older4Me',
                                                                                           'playdaddy': 'Play '
                                                                                                        'Daddy',
                                                                                           'raunchybastards': 'Raunchy '
                                                                                                              'Bastards',
                                                                                           'stockydudes': 'Stocky '
                                                                                                          'Dudes',
                                                                                           'toplatindaddies': 'Top '
                                                                                                              'Latin '
                                                                                                              'Daddies'}}]},
                                                         'URLs': {'selector': '$scene//video/@poster '
                                                                              '| '
                                                                              '$scene//div[contains(@class, '
                                                                              '"sceneImgBig")]/img/@src '
                                                                              '| '
                                                                              '//div[contains(@style, '
                                                                              '"background-image")]/@style '
                                                                              '| '
                                                                              '//*[contains(@class, '
                                                                              '"videoTrailer") or '
                                                                              'contains(@class, '
                                                                              '"bgScene")]//@srcset\n',
                                                                  'postProcess': [{'replace': [{'regex': '^(?:https:\\/\\/[\\w\\.]*?)([^.]+)\\.com.*$',
                                                                                                'with': 'https://$1.com'}]}]}},
                                              'Performers': {'Name': '$scene//div[contains(@class, '
                                                                     '"scenePerformers")]/a | '
                                                                     '$scene//div[@class="scenePerf"]/span[@class="perfName"]\n',
                                                             'URLs': {'selector': '$scene//div[contains(@class, '
                                                                                  '"scenePerformers")]/a/@href '
                                                                                  '| '
                                                                                  '$scene//div[@class="scenePerf"]/@data-href\n',
                                                                      'postProcess': [{'replace': [{'regex': '^/',
                                                                                                    'with': 'https://www.daddycarl.com/'}]}]}},
                                              'Tags': {'Name': '$scene//a[@class="sceneTagsLnk"]/text()'},
                                              'Details': {'selector': '$scene//div[contains(@class, '
                                                                      '"sceneDescription")]/text()',
                                                          'concat': '\n\n'},
                                              'Image': {'selector': '$scene//video/@poster | '
                                                                    '$scene//div[contains(@class, '
                                                                    '"sceneImgBig")]/img/@src | '
                                                                    '//div[contains(@style, '
                                                                    '"background-image")]/@style | '
                                                                    '//*[contains(@class, '
                                                                    '"videoTrailer") or '
                                                                    'contains(@class, '
                                                                    '"bgScene")]//@srcset\n',
                                                        'postProcess': [{'replace': [{'regex': '.*url\\("(.*)"\\).*',
                                                                                      'with': '$1'},
                                                                                     {'regex': '\\s*2x$',
                                                                                      'with': None}]}]}}},
                   'newStyleSite': {'common': {'$details': '//div[contains(@class, '
                                                           '"container_styled_1")]'},
                                    'scene': {'Title': '//h2[contains(@class, '
                                                       '"sectionMainTitle")][$details]',
                                              'Code': {'selector': '//link[@rel="canonical"][$details]/@href',
                                                       'postProcess': [{'replace': [{'regex': '^.*/scene/(\\d+)-.*$',
                                                                                     'with': '$1'}]}]},
                                              'Studio': {'Name': {'selector': '//link[@rel="canonical"][$details]/@href',
                                                                  'postProcess': [{'replace': [{'regex': '^(?:https:\\/\\/[\\w\\.]*?)([^.]+)\\.com.*$',
                                                                                                'with': '$1'}]},
                                                                                  {'map': {'blackboyaddictionz': 'Black '
                                                                                                                 'Boy '
                                                                                                                 'Addictionz',
                                                                                           'blacksondaddies': 'Blacks '
                                                                                                              'on '
                                                                                                              'Daddies',
                                                                                           'boundjocks': 'Bound '
                                                                                                         'Jocks',
                                                                                           'boyshalfwayhouse': 'Boys '
                                                                                                               'Halfway '
                                                                                                               'House',
                                                                                           'coltstudiogroup': 'Colt '
                                                                                                              'Studio '
                                                                                                              'Group',
                                                                                           'daddycarl': 'Daddy '
                                                                                                        'Carl',
                                                                                           'daddyluiggi': 'Daddy '
                                                                                                          'Luiggi',
                                                                                           'daddyraw': 'Daddy '
                                                                                                       'Raw',
                                                                                           'hotoldermale': 'Hot '
                                                                                                           'Older '
                                                                                                           'Male',
                                                                                           'monstercub': 'Monster '
                                                                                                         'Cub',
                                                                                           'myfirstdaddy': 'My '
                                                                                                           'First '
                                                                                                           'Daddy',
                                                                                           'mystepfucker': 'My '
                                                                                                           'Step '
                                                                                                           'Fucker',
                                                                                           'older4me': 'Older4Me',
                                                                                           'playdaddy': 'Play '
                                                                                                        'Daddy',
                                                                                           'raunchybastards': 'Raunchy '
                                                                                                              'Bastards',
                                                                                           'stockydudes': 'Stocky '
                                                                                                          'Dudes',
                                                                                           'toplatindaddies': 'Top '
                                                                                                              'Latin '
                                                                                                              'Daddies'}}]},
                                                         'URLs': {'selector': '//link[@rel="canonical"][$details]/@href',
                                                                  'postProcess': [{'replace': [{'regex': '^(?:https:\\/\\/[\\w\\.]*?)([^.]+)\\.com.*$',
                                                                                                'with': 'https://$1.com'}]}]}},
                                              'Performers': {'Name': '$details//span[contains(@class, '
                                                                     '"perfImage")]/a',
                                                             'URLs': {'selector': '//link[@rel="canonical"][$details]/@href '
                                                                                  '| '
                                                                                  '$details//span[contains(@class, '
                                                                                  '"perfImage")]/a/@href',
                                                                      'concat': '|',
                                                                      'postProcess': [{'javascript': 'var '
                                                                                                     'parts '
                                                                                                     '= '
                                                                                                     'value.split("|");\n'
                                                                                                     'var '
                                                                                                     'origin '
                                                                                                     '= '
                                                                                                     'parts[0].replace(/^(https?:\\/\\/[^\\/]+).*$/, '
                                                                                                     '"$1");\n'
                                                                                                     'return '
                                                                                                     'parts\n'
                                                                                                     '  '
                                                                                                     '.slice(1)\n'
                                                                                                     '  '
                                                                                                     '.map(function '
                                                                                                     '(p) '
                                                                                                     '{\n'
                                                                                                     '    '
                                                                                                     'return '
                                                                                                     'p.indexOf("http") '
                                                                                                     '=== '
                                                                                                     '0 '
                                                                                                     '? '
                                                                                                     'p '
                                                                                                     ': '
                                                                                                     'origin '
                                                                                                     '+ '
                                                                                                     'p;\n'
                                                                                                     '  '
                                                                                                     '})\n'
                                                                                                     '  '
                                                                                                     '.join("|");\n'}],
                                                                      'split': '|'}},
                                              'Details': {'selector': '$details//p/text()',
                                                          'concat': '\n\n'},
                                              'Date': {'selector': '($details//h5[contains(text(), '
                                                                   '"Details")]/text())[1]',
                                                       'postProcess': [{'replace': [{'regex': '^Details:\\s*',
                                                                                     'with': ''},
                                                                                    {'regex': '^(\\w{3}\\s*\\d{1,2}),\\s*(\\d{4}).*?$',
                                                                                     'with': '$1, '
                                                                                             '$2'}]},
                                                                       {'parseDate': 'Jan 2, '
                                                                                     '2006'}]},
                                              'Image': '//meta[@property="og:image"][$details]/@content',
                                              'Tags': {'Name': '$details//h5[contains(., '
                                                               '"Categories")]/a/text()'}}},
                   'performerScraper': {'common': {'$modelProfile': '//div[@class="modelProfileSidebar"]'},
                                        'performer': {'Name': '//div[@class="main_title"]/h3/text()',
                                                      'Gender': {'fixed': 'Male'},
                                                      'Height': {'selector': '$modelProfile/div/ul/li[contains(text(),"Height")]/strong/text()',
                                                                 'postProcess': [{'feetToCm': 'true'}]},
                                                      'Weight': {'selector': '$modelProfile/div/ul/li[contains(text(),"Weight")]/strong/text()',
                                                                 'postProcess': [{'replace': [{'regex': ' '
                                                                                                        'pounds$',
                                                                                               'with': ''}]},
                                                                                 {'lbToKg': 'true'}]},
                                                      'PenisLength': {'selector': '$modelProfile/div/ul/li[contains(text(),"Dick '
                                                                                  'size")]/strong/text()',
                                                                      'postProcess': [{'replace': [{'regex': '(\\d+)(\\.(\\d+) '
                                                                                                             'inches)',
                                                                                                    'with': '0.$1$2'}]},
                                                                                      {'feetToCm': 'true'}]},
                                                      'Circumcised': '$modelProfile/div/ul/li[contains(text(),"Cut")]/strong/text()',
                                                      'Tags': {'Name': '$modelProfile/div/ul/li[5]/strong/text() '
                                                                       '| '
                                                                       '$modelProfile//a[@class="tagsRnd"]/text()'},
                                                      'Images': '$modelProfile//div[@class="profile"]//img[contains(@class,"img-responsive")]/@src',
                                                      'URLs': '$modelProfile//a[contains(@href,"twitter.com")]/@href',
                                                      'Details': '$modelProfile//div[@class="main_title"]/p[not(@class)]/text()'}}},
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

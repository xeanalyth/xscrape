#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Wikidata.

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
SITE = 'wikidata'
SPEC = {'name': 'Wikidata',
 'actions': {'performerByURL': [{'action': 'scrapeJson',
                                 'url': ['https://www.wikidata.org/wiki/Q'],
                                 'queryURL': '{url}',
                                 'queryURLReplace': {'url': [{'regex': 'https://www.wikidata.org/wiki/',
                                                              'with': 'https://www.wikidata.org/wiki/Special:EntityData/'},
                                                             {'regex': '$', 'with': '.json'}]},
                                 'scraper': 'performerScraper'}],
             'performerByName': {'action': 'scrapeJson',
                                 'queryURL': 'https://query.wikidata.org/sparql?query=SELECT%20DISTINCT%20%3Fpornographic_actor%20%3Fpornographic_actorLabel%20WHERE%20{%0A%20%20SERVICE%20wikibase%3Alabel%20{%20bd%3AserviceParam%20wikibase%3Alanguage%20%22en%2Cmul%22.%20}%0A%20%20%3Fpornographic_actor%20wdt%3AP106%20wd%3AQ488111%3B%0A%20%20%20%20%20%20%20%20%20%20%20%20rdfs%3Alabel%20%3Flabel.%0A%20%20FILTER%28LANG%28%3Flabel%29%20IN%20%28%22en%22%2C%20%22mul%22%29%29.%0A%20%20FILTER%28STRSTARTS%28lcase%28%3Flabel%29%2C%20lcase%28%22{}%22%29%29%29}&format=json',
                                 'scraper': 'performerSearch'},
             'performerByFragment': []},
 'xPathScrapers': {},
 'jsonScrapers': {'performerSearch': {'performer': {'Name': 'results.bindings.#.pornographic_actorLabel.value',
                                                    'URLs': {'selector': 'results.bindings.#.pornographic_actor.value',
                                                             'postProcess': [{'replace': [{'regex': 'http:\\/\\/www.wikidata.org\\/entity\\/',
                                                                                           'with': 'https://www.wikidata.org/wiki/'}]}]}}},
                  'performerScraper': {'performer': {'Name': {'selector': '{"en":entities.*.labels.en.value,"mul":entities.*.labels.mul.value}',
                                                              'postProcess': [{'javascript': 'const '
                                                                                             '{ '
                                                                                             'en, '
                                                                                             'mul '
                                                                                             '} = '
                                                                                             'JSON.parse(value);\n'
                                                                                             'return '
                                                                                             'en '
                                                                                             '|| '
                                                                                             'mul '
                                                                                             '|| '
                                                                                             '"";\n'}]},
                                                     'Aliases': {'selector': 'entities.*.aliases.en.#.value',
                                                                 'concat': ', '},
                                                     'Images': {'selector': 'entities.*.claims.P18.#.mainsnak.datavalue.value',
                                                                'postProcess': [{'replace': [{'regex': '\\s',
                                                                                              'with': '%20'},
                                                                                             {'regex': '^',
                                                                                              'with': 'https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/'}]}]},
                                                     'Weight': {'selector': 'entities.*.claims.P2067.#.mainsnak.datavalue.value.amount',
                                                                'postProcess': [{'replace': [{'regex': '\\+',
                                                                                              'with': None}]}]},
                                                     'Birthdate': {'selector': 'entities.*.claims.P569.#.mainsnak.datavalue.value.time',
                                                                   'postProcess': [{'replace': [{'regex': '.*(\\d{4}-\\d{1,2}-\\d{1,2}).*',
                                                                                                 'with': '$1'}]}]},
                                                     'DeathDate': {'selector': 'entities.*.claims.P570.#.mainsnak.datavalue.value.time',
                                                                   'postProcess': [{'replace': [{'regex': '.*(\\d{4}-\\d{1,2}-\\d{1,2}).*',
                                                                                                 'with': '$1'}]}]},
                                                     'Height': {'selector': 'entities.*.claims.P2048.#.mainsnak.datavalue.value.amount',
                                                                'postProcess': [{'replace': [{'regex': '\\+',
                                                                                              'with': None},
                                                                                             {'regex': '\\.',
                                                                                              'with': None}]}]},
                                                     'CareerStart': {'selector': 'entities.*.claims.P2031.#.mainsnak.datavalue.value.time',
                                                                     'postProcess': [{'replace': [{'regex': '.*(\\d{4}).*',
                                                                                                   'with': '$1'}]},
                                                                                     {'javascript': 'const '
                                                                                                    'm '
                                                                                                    '= '
                                                                                                    'value.match(/\\d{4}/);\n'
                                                                                                    'return '
                                                                                                    'm '
                                                                                                    '? '
                                                                                                    'm[0] '
                                                                                                    ': '
                                                                                                    '"";\n'}]},
                                                     'CareerEnd': {'selector': 'entities.*.claims.P2031.#.mainsnak.datavalue.value.time',
                                                                   'postProcess': [{'replace': [{'regex': '.*(\\d{4}).*',
                                                                                                 'with': '$1'}]},
                                                                                   {'javascript': '// '
                                                                                                  'only '
                                                                                                  'a '
                                                                                                  'real '
                                                                                                  'second '
                                                                                                  'year '
                                                                                                  'counts '
                                                                                                  'as '
                                                                                                  'an '
                                                                                                  'end '
                                                                                                  '- '
                                                                                                  '"Present"/"-" '
                                                                                                  'mean '
                                                                                                  'ongoing\n'
                                                                                                  'const '
                                                                                                  'years '
                                                                                                  '= '
                                                                                                  'value.match(/\\d{4}/g) '
                                                                                                  '|| '
                                                                                                  '[];\n'
                                                                                                  'return '
                                                                                                  'years.length '
                                                                                                  '> '
                                                                                                  '1 '
                                                                                                  '? '
                                                                                                  'years[years.length '
                                                                                                  '- '
                                                                                                  '1] '
                                                                                                  ': '
                                                                                                  '"";\n'}]},
                                                     'Gender': {'selector': 'entities.*.claims.P21.#.mainsnak.datavalue.value.numeric-id',
                                                                'postProcess': [{'replace': [{'regex': '^',
                                                                                              'with': 'https://www.wikidata.org/wiki/Special:EntityData/Q'},
                                                                                             {'regex': '$',
                                                                                              'with': '.json'}]},
                                                                                {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'HairColor': {'selector': 'entities.*.claims.P1884.#.mainsnak.datavalue.value.numeric-id',
                                                                   'postProcess': [{'replace': [{'regex': '^',
                                                                                                 'with': 'https://www.wikidata.org/wiki/Special:EntityData/Q'},
                                                                                                {'regex': '$',
                                                                                                 'with': '.json'}]},
                                                                                   {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'EyeColor': {'selector': 'entities.*.claims.P1340.#.mainsnak.datavalue.value.numeric-id',
                                                                  'postProcess': [{'replace': [{'regex': '^',
                                                                                                'with': 'https://www.wikidata.org/wiki/Special:EntityData/Q'},
                                                                                               {'regex': '$',
                                                                                                'with': '.json'}]},
                                                                                  {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'Ethnicity': {'selector': 'entities.*.claims.P172.#.mainsnak.datavalue.value.numeric-id',
                                                                   'postProcess': [{'replace': [{'regex': '^',
                                                                                                 'with': 'https://www.wikidata.org/wiki/Special:EntityData/Q'},
                                                                                                {'regex': '$',
                                                                                                 'with': '.json'}]},
                                                                                   {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'Country': {'selector': 'entities.*.claims.P27.#.mainsnak.datavalue.value.numeric-id',
                                                                 'postProcess': [{'replace': [{'regex': '^',
                                                                                               'with': 'https://www.wikidata.org/wiki/Special:EntityData/Q'},
                                                                                              {'regex': '$',
                                                                                               'with': '.json'}]},
                                                                                 {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'URLs': {'selector': '{"insta":entities.*.claims.P2003.#.mainsnak.datavalue.value,"tw":entities.*.claims.P2002.#.mainsnak.datavalue.value}',
                                                              'postProcess': [{'javascript': 'const '
                                                                                             '{ '
                                                                                             'insta, '
                                                                                             'tw } '
                                                                                             '= '
                                                                                             'JSON.parse(value);\n'
                                                                                             'const '
                                                                                             'list '
                                                                                             '= '
                                                                                             '(v) '
                                                                                             '=> '
                                                                                             '(Array.isArray(v) '
                                                                                             '? v '
                                                                                             ': v '
                                                                                             '? '
                                                                                             '[v] '
                                                                                             ': '
                                                                                             '[]);\n'
                                                                                             'return '
                                                                                             '[\n'
                                                                                             '  '
                                                                                             '...list(insta).map((h) '
                                                                                             '=> '
                                                                                             '`https://www.instagram.com/${h}`),\n'
                                                                                             '  '
                                                                                             '...list(tw).map((h) '
                                                                                             '=> '
                                                                                             '`https://twitter.com/${h}`),\n'
                                                                                             '].join("\\n");\n'}],
                                                              'split': '\n'},
                                                     'Details': {'selector': 'entities.*.sitelinks.enwiki.title',
                                                                 'postProcess': [{'replace': [{'regex': ' ',
                                                                                               'with': '_'},
                                                                                              {'regex': '^',
                                                                                               'with': 'https://en.wikipedia.org/w/api.php?action=query&origin=*&prop=extracts&explaintext&titles='},
                                                                                              {'regex': '$',
                                                                                               'with': '&format=json'}]},
                                                                                 {'subScraper': {'selector': 'query.pages.*.extract'}}]}}}},
 'driver': {'headers': [{'Key': 'User-Agent',
                         'Value': 'Stash Scraper (https://github.com/stashapp/CommunityScrapers/; '
                                  ") generic-library/0.0'"}]}}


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

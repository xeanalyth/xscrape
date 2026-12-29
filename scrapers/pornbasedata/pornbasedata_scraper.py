#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for PornBaseData.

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
SITE = 'pornbasedata'
SPEC = {'name': 'PornBaseData',
 'actions': {'performerByURL': [{'action': 'scrapeJson',
                                 'url': ['https://pornbasedata.com/wiki/Q'],
                                 'queryURL': '{url}',
                                 'queryURLReplace': {'url': [{'regex': 'https://pornbasedata.com/wiki/',
                                                              'with': 'https://pornbasedata.com/wiki/Special:EntityData/'},
                                                             {'regex': '$', 'with': '.json'}]},
                                 'scraper': 'performerScraper'}],
             'performerByFragment': []},
 'xPathScrapers': {},
 'jsonScrapers': {'performerScraper': {'performer': {'Name': 'entities.*.labels.en.value',
                                                     'Aliases': {'selector': 'entities.*.aliases.en.#.value',
                                                                 'concat': ', '},
                                                     'Images': {'selector': 'entities.*.claims.P470.#.mainsnak.datavalue.value',
                                                                'postProcess': [{'replace': [{'regex': '\\s',
                                                                                              'with': '%20'},
                                                                                             {'regex': '^',
                                                                                              'with': 'https://pornbasedata.com/wiki/Special:Redirect/file/'}]}]},
                                                     'Weight': {'selector': 'entities.*.claims.P159.#.mainsnak.datavalue.value.amount',
                                                                'postProcess': [{'replace': [{'regex': '\\+',
                                                                                              'with': None}]}]},
                                                     'Birthdate': {'selector': 'entities.*.claims.P9.#.mainsnak.datavalue.value.time',
                                                                   'postProcess': [{'replace': [{'regex': '.*(\\d{4}-\\d{1,2}-\\d{1,2}).*',
                                                                                                 'with': '$1'}]}]},
                                                     'DeathDate': {'selector': 'entities.*.claims.P247.#.mainsnak.datavalue.value.time',
                                                                   'postProcess': [{'replace': [{'regex': '.*(\\d{4}-\\d{1,2}-\\d{1,2}).*',
                                                                                                 'with': '$1'}]}]},
                                                     'Height': {'selector': 'entities.*.claims.P156.#.mainsnak.datavalue.value.amount',
                                                                'postProcess': [{'replace': [{'regex': '\\+',
                                                                                              'with': None},
                                                                                             {'regex': '\\.',
                                                                                              'with': None}]}]},
                                                     'CareerStart': {'selector': 'entities.*.claims.P153.#.mainsnak.datavalue.value.time',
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
                                                     'CareerEnd': {'selector': 'entities.*.claims.P153.#.mainsnak.datavalue.value.time',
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
                                                     'Gender': {'fixed': 'Male'},
                                                     'HairColor': {'selector': 'entities.*.claims.P162.#.mainsnak.datavalue.value.numeric-id',
                                                                   'postProcess': [{'replace': [{'regex': '^',
                                                                                                 'with': 'https://pornbasedata.com/wiki/Special:EntityData/Q'},
                                                                                                {'regex': '$',
                                                                                                 'with': '.json'}]},
                                                                                   {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'EyeColor': {'selector': 'entities.*.claims.P386.#.mainsnak.datavalue.value.numeric-id',
                                                                  'postProcess': [{'replace': [{'regex': '^',
                                                                                                'with': 'https://pornbasedata.com/wiki/Special:EntityData/Q'},
                                                                                               {'regex': '$',
                                                                                                'with': '.json'}]},
                                                                                  {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'Ethnicity': {'selector': 'entities.*.claims.P136.#.mainsnak.datavalue.value.numeric-id',
                                                                   'postProcess': [{'replace': [{'regex': '^',
                                                                                                 'with': 'https://pornbasedata.com/wiki/Special:EntityData/Q'},
                                                                                                {'regex': '$',
                                                                                                 'with': '.json'}]},
                                                                                   {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'Country': {'selector': 'entities.*.claims.P131.#.mainsnak.datavalue.value.numeric-id',
                                                                 'postProcess': [{'replace': [{'regex': '^',
                                                                                               'with': 'https://pornbasedata.com/wiki/Special:EntityData/Q'},
                                                                                              {'regex': '$',
                                                                                               'with': '.json'}]},
                                                                                 {'subScraper': {'selector': 'entities.*.labels.en.value'}}]},
                                                     'URLs': {'selector': '{"insta":entities.*.claims.P349*.#.mainsnak.datavalue.value,"tw":entities.*.claims.P137.#.mainsnak.datavalue.value}',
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
                                                              'split': '\n'}}}},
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

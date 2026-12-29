# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pure helpers shared by the xscrape Aylo family.

Nothing in this module performs network or Stash I/O, so the site rules and the
API conversion code can both import it from a plain Python shell.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, Callable

_MISSING = object()

## Nested-value helpers


def dig(obj: Any, *keys: Any, default: Any = None) -> Any:
    """Read a nested value, trying tuple keys in order.

    ``dig(obj, "images", ("poster", "cover"), 0, "url")`` follows the same
    conventions as the community helper: a tuple tries each alternative key or
    index until one exists, and ``default`` is returned when the path breaks.
    """
    current = obj
    for key in keys:
        candidates = key if isinstance(key, tuple) else (key,)
        if isinstance(current, Mapping):
            found = _MISSING
            for candidate in candidates:
                if candidate in current:
                    found = current[candidate]
                    break
                if isinstance(candidate, int) and str(candidate) in current:
                    found = current[str(candidate)]
                    break
            current = found
        elif (isinstance(current, Sequence)
              and not isinstance(current, (str, bytes))):
            current = next(
                (current[candidate] for candidate in candidates
                 if isinstance(candidate, int)
                 and -len(current) <= candidate < len(current)),
                _MISSING,
            )
        else:
            current = _MISSING
        if current is _MISSING:
            return default
    return current


def replace_all(obj: Any, key: str, replacement: Callable[[Any], Any]) -> Any:
    """Recursively replace every value stored under ``key``."""
    if not isinstance(obj, dict):
        return obj
    result = {}
    for item_key, value in obj.items():
        if item_key == key:
            if isinstance(value, list):
                result[item_key] = [replacement(item) for item in value]
            else:
                result[item_key] = replacement(value)
        elif isinstance(value, dict):
            result[item_key] = replace_all(value, key, replacement)
        elif isinstance(value, list):
            result[item_key] = [replace_all(item, key, replacement)
                                for item in value]
        else:
            result[item_key] = value
    return result


def replace_at(obj: Any, *path: str,
               replacement: Callable[[Any], Any]) -> Any:
    """Replace a value at a nested path, leaving a broken path unchanged."""
    def inner(current: Any, *keys: str) -> Any:
        if not keys or not isinstance(current, dict) or keys[0] not in current:
            return current
        key = keys[0]
        if len(keys) == 1:
            value = current[key]
            if isinstance(value, list):
                return {**current, key: [replacement(item) for item in value]}
            return {**current, key: replacement(value)}
        return {**current, key: inner(current[key], *keys[1:])}
    return inner(obj, *path)


## Text


def clean_details(value: Any) -> str:
    """Collapse HTML entities and repeated whitespace in an API description."""
    from html import unescape

    text = unescape(str(value or ""))
    return "\n".join(
        " ".join(part.strip(" ").split())
        for part in text.split("\n")
    )


def normalise_search_query(query: str) -> str:
    """Strip downloader noise that makes Aylo title searches too narrow."""
    text = re.sub(
        r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$",
        "", str(query or ""),
    )
    text = re.sub(r"(?i)^\s*\d{5,}\s*[-_. ]+", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd|x264|x265|hevc)\b)+\s*$",
        "", text,
    )
    text = re.sub(r"(?i)\s*[-–—]\s*xxx\s+videos?\s*$", "", text)
    return " ".join(text.split())


## Lodash-compatible slugify
#
# Aylo builds its canonical URLs with lodash's kebabCase.  The regexes below
# are a dependency-free port of that function so the family no longer needs
# the community ``AyloAPI.slugger`` module.

_RS_ASTRAL_RANGE = "\\ud800-\\udfff"
_RS_COMBO_MARKS_RANGE = "\\u0300-\\u036f"
_RE_COMBO_HALF_MARKS_RANGE = "\\ufe20-\\ufe2f"
_RS_COMBO_SYMBOLS_RANGE = "\\u20d0-\\u20ff"
_RS_COMBO_MARKS_EXTENDED_RANGE = "\\u1ab0-\\u1aff"
_RS_COMBO_MARKS_SUPPLEMENT_RANGE = "\\u1dc0-\\u1dff"
_RS_COMBO_RANGE = (
    _RS_COMBO_MARKS_RANGE
    + _RE_COMBO_HALF_MARKS_RANGE
    + _RS_COMBO_SYMBOLS_RANGE
    + _RS_COMBO_MARKS_EXTENDED_RANGE
    + _RS_COMBO_MARKS_SUPPLEMENT_RANGE
)
_RS_DINGBAT_RANGE = "\\u2700-\\u27bf"
_RS_LOWER_RANGE = "a-z\\xdf-\\xf6\\xf8-\\xff"
_RS_MATH_OP_RANGE = "\\xac\\xb1\\xd7\\xf7"
_RS_NON_CHAR_RANGE = "\\x00-\\x2f\\x3a-\\x40\\x5b-\\x60\\x7b-\\xbf"
_RS_PUNCTUATION_RANGE = "\\u2000-\\u206f"
_RS_SPACE_RANGE = (
    " \\t\\x0b\\f\\xa0\\ufeff\\n\\r\\u2028\\u2029\\u1680\\u180e"
    "\\u2000\\u2001\\u2002\\u2003\\u2004\\u2005\\u2006\\u2007\\u2008"
    "\\u2009\\u200a\\u202f\\u205f\\u3000"
)
_RS_UPPER_RANGE = "A-Z\\xc0-\\xd6\\xd8-\\xde"
_RS_VAR_RANGE = "\\ufe0e\\ufe0f"
_RS_BREAK_RANGE = (
    _RS_MATH_OP_RANGE + _RS_NON_CHAR_RANGE + _RS_PUNCTUATION_RANGE
    + _RS_SPACE_RANGE
)

_RS_APOS = "['\u2019]"
_RS_BREAK = "[" + _RS_BREAK_RANGE + "]"
_RS_COMBO = "[" + _RS_COMBO_RANGE + "]"
_RS_DIGIT = "\\d"
_RS_DINGBAT = "[" + _RS_DINGBAT_RANGE + "]"
_RS_LOWER = "[" + _RS_LOWER_RANGE + "]"
_RS_MISC = (
    "[^" + _RS_ASTRAL_RANGE + _RS_BREAK_RANGE + _RS_DIGIT
    + _RS_DINGBAT_RANGE + _RS_LOWER_RANGE + _RS_UPPER_RANGE + "]"
)
_RS_FITZ = "\\ud83c[\\udffb-\\udfff]"
_RS_MODIFIER = "(?:" + _RS_COMBO + "|" + _RS_FITZ + ")"
_RS_NON_ASTRAL = "[^" + _RS_ASTRAL_RANGE + "]"
_RS_REGIONAL = "(?:\\ud83c[\\udde6-\\uddff]){2}"
_RS_SURR_PAIR = "[\\ud800-\\udbff][\\udc00-\\udfff]"
_RS_UPPER = "[" + _RS_UPPER_RANGE + "]"
_RS_ZWJ = "\\u200d"

_RS_MISC_LOWER = "(?:" + _RS_LOWER + "|" + _RS_MISC + ")"
_RS_MISC_UPPER = "(?:" + _RS_UPPER + "|" + _RS_MISC + ")"
_RS_OPT_CONTR_LOWER = (
    "(?:" + _RS_APOS + "(?:d|ll|m|re|s|t|ve))?"
)
_RS_OPT_CONTR_UPPER = (
    "(?:" + _RS_APOS + "(?:D|LL|M|RE|S|T|VE))?"
)
_RE_OPT_MOD = _RS_MODIFIER + "?"
_RS_OPT_VAR = "[" + _RS_VAR_RANGE + "]?"
_RS_OPT_JOIN = (
    "(?:" + _RS_ZWJ + "(?:" + "|".join(
        (_RS_NON_ASTRAL, _RS_REGIONAL, _RS_SURR_PAIR))
    + ")" + _RS_OPT_VAR + _RE_OPT_MOD + ")*"
)
_RS_ORD_LOWER = "\\d*(?:1st|2nd|3rd|(?![123])\\dth)(?=\\b|[A-Z_])"
_RS_ORD_UPPER = "\\d*(?:1ST|2ND|3RD|(?![123])\\dTH)(?=\\b|[a-z_])"
_RS_SEQ = _RS_OPT_VAR + _RE_OPT_MOD + _RS_OPT_JOIN
_RS_EMOJI = (
    "(?:" + "|".join((_RS_DINGBAT, _RS_REGIONAL, _RS_SURR_PAIR)) + ")"
    + _RS_SEQ
)

_RE_UNICODE_WORDS = re.compile(
    "|".join(
        [
            _RS_UPPER + "?" + _RS_LOWER + "+" + _RS_OPT_CONTR_LOWER
            + "(?=" + "|".join((_RS_BREAK, _RS_UPPER, "$")) + ")",
            _RS_MISC_UPPER + "+" + _RS_OPT_CONTR_UPPER
            + "(?=" + "|".join((_RS_BREAK, _RS_UPPER + _RS_MISC_LOWER, "$"))
            + ")",
            _RS_UPPER + "?" + _RS_MISC_LOWER + "+" + _RS_OPT_CONTR_LOWER,
            _RS_UPPER + "+" + _RS_OPT_CONTR_UPPER,
            _RS_ORD_UPPER,
            _RS_ORD_LOWER,
            _RS_DIGIT + "+",
            _RS_EMOJI,
        ]
    )
)

_RE_ASCII_WORDS = re.compile(r"[^\x00-\x2f\x3a-\x40\x5b-\x60\x7b-\x7f]+")


def slugify(value: Any) -> str:
    """Return the lodash kebab-case slug Aylo uses for its canonical URLs."""
    cleaned = re.sub("['\u2019]", "", str(value or ""))
    if _RE_UNICODE_WORDS.search(cleaned):
        return "-".join(_RE_UNICODE_WORDS.findall(cleaned)).lower()
    return "-".join(_RE_ASCII_WORDS.findall(cleaned)).lower()


## Country guessing

_US_STATE_CODES = {
    "ak", "al", "ar", "az", "ca", "co", "ct", "dc", "de", "fl", "ga", "hi",
    "ia", "id", "il", "in", "ks", "ky", "la", "ma", "md", "me", "mi", "mn",
    "mo", "ms", "mt", "nc", "nd", "ne", "nh", "nj", "nm", "nv", "ny", "oh",
    "ok", "or", "pa", "ri", "sc", "sd", "tn", "tx", "ut", "va", "vt", "wa",
    "wi", "wv", "wy",
}
_US_STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york", "north carolina", "north dakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhode island", "south carolina",
    "south dakota", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "west virginia", "wisconsin", "wyoming",
}
_DEMONYMS = {
    "american": "USA",
    "african american": "USA",
    "british": "United Kingdom",
    "english": "United Kingdom",
    "scottish": "United Kingdom",
    "welsh": "United Kingdom",
    "irish": "Ireland",
    "canadian": "Canada",
    "mexican": "Mexico",
    "brazilian": "Brazil",
    "argentinian": "Argentina",
    "argentine": "Argentina",
    "colombian": "Colombia",
    "venezuelan": "Venezuela",
    "dominican": "Dominican Republic",
    "cuban": "Cuba",
    "puerto rican": "Puerto Rico",
    "czech": "Czech Republic",
    "slovak": "Slovakia",
    "hungarian": "Hungary",
    "polish": "Poland",
    "russian": "Russia",
    "ukrainian": "Ukraine",
    "romanian": "Romania",
    "bulgarian": "Bulgaria",
    "german": "Germany",
    "austrian": "Austria",
    "swiss": "Switzerland",
    "french": "France",
    "spanish": "Spain",
    "portuguese": "Portugal",
    "italian": "Italy",
    "dutch": "Netherlands",
    "belgian": "Belgium",
    "swedish": "Sweden",
    "norwegian": "Norway",
    "danish": "Denmark",
    "finnish": "Finland",
    "icelandic": "Iceland",
    "greek": "Greece",
    "turkish": "Turkey",
    "israeli": "Israel",
    "lebanese": "Lebanon",
    "syrian": "Syria",
    "iranian": "Iran",
    "iraqi": "Iraq",
    "indian": "India",
    "pakistani": "Pakistan",
    "bangladeshi": "Bangladesh",
    "nepalese": "Nepal",
    "sri lankan": "Sri Lanka",
    "thai": "Thailand",
    "vietnamese": "Vietnam",
    "filipino": "Philippines",
    "indonesian": "Indonesia",
    "malaysian": "Malaysia",
    "singaporean": "Singapore",
    "chinese": "China",
    "japanese": "Japan",
    "korean": "South Korea",
    "south korean": "South Korea",
    "australian": "Australia",
    "new zealander": "New Zealand",
    "south african": "South Africa",
    "nigerian": "Nigeria",
    "kenyan": "Kenya",
    "moroccan": "Morocco",
    "egyptian": "Egypt",
    "tunisian": "Tunisia",
    "algerian": "Algeria",
}


def guess_country(value: Any) -> str:
    """Best-effort country name for an Aylo ``birthPlace`` string.

    A multipart place such as ``Miami, Florida`` or ``Los Angeles, CA`` maps to
    ``USA``; a known demonym maps to its country.  Unknown text is returned
    unchanged so a real country name is not lost.
    """
    text = str(value or "")
    for index, part in enumerate(text.split(",")):
        part = part.strip().lower()
        if part in _US_STATES:
            return "USA"
        if index and part in _US_STATE_CODES:
            return "USA"
        if part in _DEMONYMS:
            return _DEMONYMS[part]
    return text

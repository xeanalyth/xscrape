# SPDX-License-Identifier: AGPL-3.0-or-later
"""Helpers for normalising JSON sent to Stash script scrapers."""

from typing import Any, Dict, Optional


# Stash unmarshals these ScrapedMovie / ScrapedPerformer fields as strings.
STRING_NUMERIC_FIELDS = frozenset({
    "duration",
    "height",
    "weight",
})


def coerce_stash_field(key: str, value: Any) -> Any:
    """Return *value* in the JSON shape Stash expects for *key*.

    Stash rejects numeric ``duration``, ``height`` and ``weight`` values and
    boolean ``circumcised`` values with an unmarshal error.  Search list
    results also use these fields, so normalising happens at output time and
    leaves the internal parser values untouched.
    """
    if key == "circumcised" and isinstance(value, bool):
        return "Cut" if value else "Uncut"
    if key in STRING_NUMERIC_FIELDS and isinstance(value, (int, float)) \
            and not isinstance(value, bool):
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)
    return value


def apply_field_aliases(
        key: str, value: Any, aliases: Dict[str, Optional[str]]) -> tuple:
    """Map a scraper field name to its Stash field name.

    Returns ``(new_key, new_value)``.  A ``None`` new key means the field
    should be dropped from the Stash result.
    """
    if key in aliases:
        mapped = aliases[key]
        if mapped is None:
            return None, None
        return mapped, value
    return key, value


def normalise_stash_result(value: Any) -> Any:
    """Recursively normalise a script-scraper result for Stash JSON output."""
    if isinstance(value, dict):
        result: Dict[str, Any] = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                try:
                    from .tags import normalise_tag_list
                except Exception:
                    try:
                        from xscrape_common.tags import normalise_tag_list
                    except Exception:
                        normalise_tag_list = None
                if normalise_tag_list is not None:
                    result[key] = normalise_tag_list(item)
                else:
                    result[key] = [
                        {k: v for k, v in tag.items()
                         if k not in ("url", "urls")}
                        if isinstance(tag, dict) else {"name": str(tag)}
                        for tag in item
                    ]
                continue
            result[key] = coerce_stash_field(key, normalise_stash_result(item))
        return result
    if isinstance(value, list):
        return [normalise_stash_result(item) for item in value]
    return value

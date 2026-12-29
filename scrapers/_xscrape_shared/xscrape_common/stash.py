# SPDX-License-Identifier: AGPL-3.0-or-later
"""Helpers for normalising JSON sent to Stash script scrapers."""

from typing import Any, Dict, Optional


# Stash unmarshals these ScrapedPerformer fields as strings.
STRING_NUMERIC_FIELDS = frozenset({
    "height",
    "weight",
})


def _stringify_number(value: Any) -> Any:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)
    return value


def _scene_duration(value: Any) -> Any:
    """Return a ``ScrapedScene.duration`` value as an integer."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        try:
            return int(text)
        except ValueError:
            try:
                number = float(text)
            except ValueError:
                return value
            if number.is_integer():
                return int(number)
    return value


def _is_movie_result(value: Dict[str, Any]) -> bool:
    """Identify a ScrapedMovie/group result rather than a scene or performer.

    Stash's ScrapedMovie uses ``name`` while ScrapedScene uses ``title``.
    Performers also use ``name`` but have no ``duration`` field, so treating
    them as movies here is harmless.
    """
    return "name" in value and "title" not in value


def coerce_stash_field(key: str, value: Any, *, movie: bool = False) -> Any:
    """Return *value* in the JSON shape Stash expects for *key*.

    Stash's ``ScrapedScene.duration`` is an integer while
    ``ScrapedMovie.duration`` and ``ScrapedPerformer.height``/``weight`` are
    strings.  Boolean ``circumcised`` values are converted to their labels.
    Search list results use the same shapes, so normalising happens at output
    time and leaves the internal parser values untouched.
    """
    if key == "circumcised" and isinstance(value, bool):
        return "Cut" if value else "Uncut"
    if key == "duration":
        return _stringify_number(value) if movie else _scene_duration(value)
    if key in STRING_NUMERIC_FIELDS:
        return _stringify_number(value)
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
        movie = _is_movie_result(value)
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
            result[key] = coerce_stash_field(
                key, normalise_stash_result(item), movie=movie)
        return result
    if isinstance(value, list):
        return [normalise_stash_result(item) for item in value]
    return value

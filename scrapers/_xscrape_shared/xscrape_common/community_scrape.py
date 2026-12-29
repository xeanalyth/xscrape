# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execute adopted community XPath/JSON scraper definitions as script scrapers.

The community collection publishes many scrapers as Stash YAML XPath or JSON
selectors.  xscrape packages are script scrapers, so adopted packages embed the
compiled field definitions in their Python entry point and use this helper to
fetch pages, evaluate the selectors and map results to the Stash JSON schema.

Only the standard library plus lxml (already a Stash runtime dependency) are
used.  Requests honour the standard proxy environment variables and the
package's ``<SITE>_PROXY`` override through :mod:`xscrape_common.web`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html as _html
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import quote_plus, urljoin, urlsplit

from .index import run_index_cli
from .web import WebError, clean_text, get_json, get_text, parse_html


_SITE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)


class SpecError(RuntimeError):
    """Raised when an embedded scraper definition cannot be evaluated."""


# ---------------------------------------------------------------------------
# Small value helpers
# ---------------------------------------------------------------------------


def _as_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _node_text(value: Any) -> str:
    if isinstance(value, str):
        text = value
    else:
        getter = getattr(value, "text_content", None)
        if callable(getter):
            text = getter()
        else:
            text = str(value)
    text = _html.unescape(str(text or ""))
    return re.sub(r"\s+", " ", text).strip()


def _clean_output(value: Any) -> Any:
    if isinstance(value, str):
        value = value.replace("\xa0", " ").strip()
        if "\n" not in value:
            value = re.sub(r"[ \t]+", " ", value)
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return value


def _regex_replacement(value: Any) -> str:
    text = "" if value is None else str(value)
    text = re.sub(r"\$\{(\d+)\}", r"\\g<\1>", text)
    text = re.sub(r"\$(\d+)", r"\\g<\1>", text)
    return text


def _apply_replace(value: str, rules: Any) -> str:
    items = rules if isinstance(rules, list) else [rules]
    text = value
    for item in items:
        if not isinstance(item, dict):
            continue
        pattern = item.get("regex")
        if pattern is None:
            continue
        try:
            text = re.sub(str(pattern), _regex_replacement(item.get("with")),
                          text)
        except re.error as exc:
            raise SpecError(f"invalid replace regex {pattern!r}: {exc}") from exc
    return text


_GO_DATE_MAP = {
    "2006": "%Y", "06": "%y", "01": "%m", "1": "%m",
    "02": "%d", "2": "%d", "_2": "%d",
    "January": "%B", "Jan": "%b",
    "15": "%H", "03": "%I", "3": "%I",
    "04": "%M", "4": "%M", "05": "%S", "5": "%S",
    "PM": "%p", "pm": "%p", "MST": "%Z", "-0700": "%z",
}
_GO_DATE_TOKEN_RE = re.compile(
    "|".join(sorted((re.escape(key) for key in _GO_DATE_MAP),
                    key=len, reverse=True)))


def _go_layout_to_strptime(layout: str) -> str:
    return _GO_DATE_TOKEN_RE.sub(lambda m: _GO_DATE_MAP[m.group(0)],
                                 layout)


def _parse_date(value: str, layout: Any) -> str:
    if isinstance(layout, (list, tuple)):
        for item in layout:
            result = _parse_date(value, item)
            if result:
                return result
        return ""
    text = str(value or "").strip()
    if not text:
        return ""
    if isinstance(layout, (dt.date, dt.datetime)):
        layout = layout.strftime("%Y-%m-%d")
    fmt = _go_layout_to_strptime(str(layout or ""))
    try:
        parsed = dt.datetime.strptime(text, fmt)
        return parsed.strftime("%Y-%m-%d")
    except ValueError:
        pass
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text)
    if match:
        return match.group(0)
    return ""


def _feet_to_cm(value: str) -> str:
    text = str(value or "").strip().lower()
    match = re.search(r"(\d+)\s*(?:'|ft|feet)?\s*(\d+(?:\.\d+)?)?\s*(?:\"|in|inch)?", text)
    if not match:
        return ""
    feet_text, inches_text = match.group(1), match.group(2)
    if match.group(2) is None and ("'" not in text and "ft" not in text
                                   and "feet" not in text):
        # A bare number in these definitions is a decimal-inch value.
        try:
            return str(round(float(text) * 2.54))
        except ValueError:
            return ""
    feet = int(feet_text or 0)
    inches = float(inches_text or 0)
    return str(round((feet * 12 + inches) * 2.54))


def _lb_to_kg(value: str) -> str:
    match = re.search(r"(\d+(?:\.\d+)?)", str(value or ""))
    if not match:
        return ""
    return str(round(float(match.group(1)) * 0.45359237))


def _apply_javascript(code: str, value: Any) -> Any:
    text = _as_str(value)
    if "var parts = value.split" in code:
        parts = text.split("|")
        if not parts:
            return ""
        origin_match = re.match(r"^(https?://[^/]+).*$", parts[0])
        origin = origin_match.group(1) if origin_match else parts[0]
        return "|".join(
            part if part.startswith("http") else origin + part
            for part in parts[1:])
    if "Uncut|Cut" in code:
        match = re.search(r"(Uncut|Cut)", text)
        return match.group(1) if match else ""
    if "const years = value.match" in code:
        years = re.findall(r"\d{4}", text)
        return years[-1] if len(years) > 1 else ""
    if "const m = value.match(/\\d{4}/)" in code:
        match = re.search(r"\d{4}", text)
        return match.group(0) if match else ""
    if "const date = value.match" in code:
        match = re.search(r"\w+ \d+, \d{4}", text)
        if not match:
            match = re.search(r"\d{4}", text)
        return match.group(0) if match else ""
    if "const { insta, tw } = JSON.parse" in code:
        try:
            payload = json.loads(text)
        except ValueError:
            return ""
        def _items(item: Any) -> List[str]:
            if isinstance(item, list):
                return [str(entry) for entry in item if entry]
            return [str(item)] if item else []
        urls = [f"https://www.instagram.com/{handle}"
                for handle in _items(payload.get("insta"))]
        urls += [f"https://twitter.com/{handle}"
                 for handle in _items(payload.get("tw"))]
        return "\n".join(urls)
    if "const { en, mul } = JSON.parse" in code:
        try:
            payload = json.loads(text)
        except ValueError:
            return ""
        return str(payload.get("en") or payload.get("mul") or "")
    return value


def _replace_variables(selector: str, common: Dict[str, str]) -> str:
    if not common or "$" not in selector:
        return selector
    text = selector
    for name in sorted(common, key=len, reverse=True):
        expression = str(common[name] or "").strip()
        if not expression:
            continue
        replacement = expression
        if not (expression.startswith("[") or expression.startswith("not(")):
            replacement = "(" + expression + ")"
        text = re.sub(re.escape(name) + r"(?![A-Za-z0-9_])",
                      lambda _match, value=replacement: value, text)
    return text


# ---------------------------------------------------------------------------
# Selector evaluation
# ---------------------------------------------------------------------------


def _eval_json_path(data: Any, selector: str) -> List[Any]:
    text = str(selector or "").strip()
    if not text:
        return []
    if text.startswith("{") and text.endswith("}"):
        result: Dict[str, Any] = {}
        for key, expr in re.findall(r'"([^"]+)"\s*:\s*([^,}]+)', text):
            values = _eval_json_path(data, expr.strip())
            if not values:
                result[key] = None
            elif len(values) == 1:
                result[key] = values[0]
            else:
                result[key] = values
        return [json.dumps(result, separators=(",", ":"), ensure_ascii=False)]

    values: List[Any] = [data]
    for segment in text.split("."):
        segment = segment.strip()
        if not segment:
            continue
        next_values: List[Any] = []
        if segment == "@flatten":
            stack = list(values)
            flat: List[Any] = []
            while stack:
                item = stack.pop(0)
                if isinstance(item, list):
                    stack = list(item) + stack
                else:
                    flat.append(item)
            values = flat
            continue
        filter_match = re.fullmatch(r"#\((.+)\)#", segment)
        if filter_match:
            condition = filter_match.group(1).strip()
            cond_match = re.fullmatch(
                r"([^!=]+?)\s*(==|!=)\s*[\"']([^\"']*)[\"']", condition)
            kept: List[Any] = []
            for item in values:
                if cond_match:
                    path_part = cond_match.group(1).strip()
                    parts = [part for part in path_part.split(".") if part]
                    current = item
                    for part in parts:
                        if isinstance(current, dict):
                            current = current.get(part)
                        elif isinstance(current, list):
                            try:
                                current = current[int(part)]
                            except (ValueError, IndexError):
                                current = None
                        else:
                            current = None
                            break
                    expected = cond_match.group(3)
                    matches = _as_str(current) == expected
                    if cond_match.group(2) == "!=":
                        matches = not matches
                    if matches:
                        kept.append(item)
                else:
                    kept.append(item)
            values = kept
            continue
        for item in values:
            if segment in ("#", "*"):
                if isinstance(item, list):
                    next_values.extend(item)
                elif isinstance(item, dict):
                    next_values.extend(item.values())
                elif item is not None:
                    next_values.append(item)
            elif segment.isdigit():
                if isinstance(item, list):
                    try:
                        next_values.append(item[int(segment)])
                    except IndexError:
                        pass
                elif isinstance(item, dict) and segment in item:
                    next_values.append(item[segment])
            else:
                if isinstance(item, dict):
                    if segment in item:
                        next_values.append(item[segment])
                elif isinstance(item, list):
                    for entry in item:
                        if isinstance(entry, dict) and segment in entry:
                            next_values.append(entry[segment])
        values = next_values
        if not values:
            break
    return values


def _eval_xpath_nodes(tree: Any, selector: str) -> List[Any]:
    if tree is None or not selector:
        return []
    try:
        result = tree.xpath(selector)
    except Exception:
        return []
    if isinstance(result, list):
        return result
    if result is None:
        return []
    return [result]


def _apply_field_postprocess(values: List[Any], spec: Dict[str, Any],
                             context: Dict[str, Any]) -> List[Any]:
    postprocess = spec.get("postProcess")
    if not postprocess:
        return values
    items = postprocess if isinstance(postprocess, list) else [postprocess]
    current = list(values)
    for proc in items:
        if isinstance(proc, str):
            continue
        if not isinstance(proc, dict):
            continue
        if "subScraper" in proc:
            sub = proc.get("subScraper")
            expanded: List[Any] = []
            for item in current:
                url = _as_str(item).strip()
                if not url:
                    continue
                try:
                    document = _fetch_document(url, context)
                except Exception:
                    continue
                sub_values = _evaluate_field(sub, document, context)
                expanded.extend(sub_values)
            current = expanded
            continue
        if "javascript" in proc:
            current = [_apply_javascript(str(proc.get("javascript") or ""),
                                         item)
                       for item in current]
            continue
        if "replace" in proc:
            current = [_apply_replace(_as_str(item), proc.get("replace"))
                       for item in current]
            continue
        if "map" in proc:
            mapping = proc.get("map") or {}
            mapped_values = []
            for item in current:
                text = _as_str(item)
                if text in mapping:
                    value = mapping[text]
                    mapped_values.append("" if value is None else value)
                else:
                    mapped_values.append(item)
            current = mapped_values
            continue
        if "parseDate" in proc:
            current = [_parse_date(_as_str(item), proc.get("parseDate"))
                       for item in current]
            continue
        if "feetToCm" in proc:
            current = [_feet_to_cm(_as_str(item)) for item in current]
            continue
        if "lbToKg" in proc:
            current = [_lb_to_kg(_as_str(item)) for item in current]
            continue
    return current


def _evaluate_field(spec: Any, document: Any,
                    context: Dict[str, Any]) -> List[Any]:
    if isinstance(spec, str):
        spec = {"selector": spec}
    if not isinstance(spec, dict):
        return []
    if "fixed" in spec:
        values: List[Any] = [spec.get("fixed")]
    elif "selector" in spec:
        selector = str(spec.get("selector") or "")
        if context["mode"] == "xpath":
            selector = _replace_variables(selector, context.get("common") or {})
            raw_nodes = _eval_xpath_nodes(document, selector)
            values = [_node_text(node) for node in raw_nodes]
        else:
            values = _eval_json_path(document, selector)
            values = [value for value in values if value is not None]
    else:
        values = []

    if spec.get("concat") is not None and values:
        separator = _as_str(spec.get("concat"))
        values = [separator.join(_as_str(value) for value in values)]

    values = _apply_field_postprocess(values, spec, context)

    split = spec.get("split")
    if split is not None:
        separator = _as_str(split)
        split_values: List[Any] = []
        for value in values:
            if value is None:
                continue
            text = _as_str(value)
            if separator:
                split_values.extend(text.split(separator))
            else:
                split_values.extend(list(text))
        values = split_values

    result: List[Any] = []
    for value in values:
        cleaned = _clean_output(_as_str(value) if not isinstance(value, (dict, list))
                                else value)
        if cleaned not in (None, ""):
            result.append(cleaned)
    return result


# ---------------------------------------------------------------------------
# HTTP and document handling
# ---------------------------------------------------------------------------


def _normalise_host(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _driver_headers(spec: Dict[str, Any]) -> Dict[str, str]:
    headers: Dict[str, str] = {}
    driver = spec.get("driver") or {}
    for item in driver.get("headers") or []:
        if isinstance(item, dict) and item.get("Key"):
            headers[str(item["Key"])] = str(item.get("Value") or "")
    return headers


def _driver_cookies(spec: Dict[str, Any], url: str) -> Dict[str, str]:
    host = _normalise_host(url)
    result: Dict[str, str] = {}
    driver = spec.get("driver") or {}
    for group in driver.get("cookies") or []:
        if not isinstance(group, dict):
            continue
        for cookie in group.get("Cookies") or []:
            if not isinstance(cookie, dict):
                continue
            domain = str(cookie.get("Domain") or "").lstrip(".").lower()
            group_host = _normalise_host(str(group.get("CookieURL") or ""))
            if domain:
                matched = host == domain or host.endswith("." + domain)
            else:
                matched = bool(group_host and (
                    host == group_host or host.endswith("." + group_host)))
            if not matched:
                continue
            name = str(cookie.get("Name") or "")
            if not name:
                continue
            result[name] = str(cookie.get("Value") or "")
    return result


def _fetch_document(url: str, context: Dict[str, Any]) -> Any:
    cache = context.setdefault("cache", {})
    if url in cache:
        return cache[url]
    mode = context["mode"]
    headers = _driver_headers(context["spec"])
    cookies = _driver_cookies(context["spec"], url)
    if cookies and not any(key.casefold() == "cookie" for key in headers):
        headers["Cookie"] = "; ".join(
            f"{name}={value}" for name, value in cookies.items())
    site = context.get("site")
    proxy = context.get("proxy")
    try:
        if mode == "json":
            document = get_json(url, site=site, headers=headers, proxy=proxy,
                                timeout=40.0)
        else:
            markup = get_text(url, site=site, headers=headers, proxy=proxy,
                              timeout=40.0)
            document = parse_html(markup)
    except (WebError, ValueError) as exc:
        raise SpecError(str(exc)) from exc
    cache[url] = document
    return document


def _apply_url_replacements(url: str, rules: Any) -> str:
    if not isinstance(rules, dict):
        return url
    replacements = rules.get("url") or []
    return _apply_replace(url, replacements)


def _action_entries(value: Any) -> List[Dict[str, Any]]:
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    return []


def _normalise_match_url(url: str) -> str:
    text = str(url or "").strip()
    text = re.sub(r"^https?://", "", text, flags=re.I)
    text = re.sub(r"^www\.", "", text, flags=re.I)
    return text.lower()


def _pattern_matches(url: str, pattern: Any) -> bool:
    text = str(pattern or "").strip().strip("\"'")
    if not text:
        return False
    text = re.sub(r"^https?://", "", text, flags=re.I)
    text = re.sub(r"^www\.", "", text, flags=re.I)
    text = text.lstrip("/")
    normalised = _normalise_match_url(url)
    if not text:
        return True
    if "/" not in text:
        host, path = text, ""
    else:
        host, path = text.split("/", 1)
    binding = "." in host and host.startswith(".")
    if binding:
        host = host.lstrip(".")
    url_host = _normalise_match_url(url).split("/", 1)[0]
    if not (url_host == host or url_host.endswith("." + host)):
        return False
    if path:
        try:
            url_path = urlsplit(url).path
            query = urlsplit(url).query
            combined = (url_path + ("?" + query if query else "")).lstrip("/")
        except ValueError:
            combined = normalised
        if path not in combined:
            return False
    return True


def _select_action_block(entries: List[Dict[str, Any]], url: str
                         ) -> Optional[Dict[str, Any]]:
    for entry in entries:
        patterns = entry.get("url")
        if isinstance(patterns, str):
            patterns = [patterns]
        if patterns and any(_pattern_matches(url, pattern)
                            for pattern in patterns):
            return entry
    if len(entries) == 1 and not entries[0].get("url"):
        return entries[0]
    return None


def _query_url(block: Dict[str, Any], target_url: str,
               search_text: str = "") -> str:
    raw = block.get("queryURL")
    if raw:
        query = str(raw)
        if search_text:
            query = query.replace("{}", quote_plus(search_text))
            query = query.replace("{searchString}", quote_plus(search_text))
        if target_url:
            query = query.replace("{url}", target_url)
    else:
        query = target_url
    query = _apply_url_replacements(query, block.get("queryURLReplace"))
    query = _apply_url_replacements(query, block.get("urlReplace"))
    return query


# ---------------------------------------------------------------------------
# Result mapping
# ---------------------------------------------------------------------------


def _absolute(value: Any, base_url: str) -> str:
    text = _as_str(value).strip()
    if not text:
        return ""
    if text.startswith("//"):
        return "https:" + text
    if text.startswith("/") and base_url:
        try:
            parts = urlsplit(base_url)
            if parts.scheme and parts.netloc:
                return f"{parts.scheme}://{parts.netloc}{text}"
        except ValueError:
            pass
    return text


def _normalise_url_list(values: Iterable[Any], base_url: str) -> List[str]:
    result: List[str] = []
    for value in values:
        for line in _as_str(value).splitlines():
            url = _absolute(line.strip(), base_url)
            if url and url not in result:
                result.append(url)
    return result


def _first(values: Sequence[Any]) -> str:
    for value in values:
        text = _as_str(value).strip()
        if text:
            return text
    return ""


def _at(values: Sequence[Any], index: int) -> str:
    if index < len(values):
        return _as_str(values[index]).strip()
    if len(values) == 1:
        return _as_str(values[0]).strip()
    return ""


def _evaluate_object_fields(field_map: Dict[str, Any], document: Any,
                            context: Dict[str, Any]) -> Dict[str, List[Any]]:
    return {
        key: _evaluate_field(field_spec, document, context)
        for key, field_spec in (field_map or {}).items()
    }


def _map_nested_object(field_map: Dict[str, Any], document: Any,
                       context: Dict[str, Any]) -> Dict[str, Any]:
    values = _evaluate_object_fields(field_map, document, context)
    result: Dict[str, Any] = {}
    name = _first(values.get("Name") or [])
    if name:
        result["name"] = name
    urls = _normalise_url_list(values.get("URLs") or values.get("URL") or [],
                               context.get("source_url") or "")
    if urls:
        result["urls"] = urls
    front = _first(values.get("FrontImage") or [])
    if front:
        result["front_image"] = _absolute(front, context.get("source_url") or "")
    back = _first(values.get("BackImage") or [])
    if back:
        result["back_image"] = _absolute(back, context.get("source_url") or "")
    return result


def _pair_nested_objects(field_map: Dict[str, Any], document: Any,
                         context: Dict[str, Any]) -> List[Dict[str, Any]]:
    values = _evaluate_object_fields(field_map, document, context)
    names = [_as_str(item).strip() for item in values.get("Name") or []]
    url_values = values.get("URLs") or values.get("URL") or []
    urls = [_as_str(item).strip() for item in url_values]
    front_values = [_as_str(item).strip()
                    for item in values.get("FrontImage") or []]
    count = max(len(names), len(urls), len(front_values))
    result: List[Dict[str, Any]] = []
    for index in range(count):
        name = _at(names, index)
        if not name:
            continue
        item: Dict[str, Any] = {"name": name}
        url = _at(urls, index)
        if url:
            item["urls"] = _normalise_url_list([url],
                                               context.get("source_url") or "")
        front = _at(front_values, index)
        if front:
            item["front_image"] = _absolute(
                front, context.get("source_url") or "")
        result.append(item)
    return result


def _map_aliases(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(item) for item in value if item)
    return _as_str(value).strip()


def _map_tags(field_map: Dict[str, Any], document: Any,
              context: Dict[str, Any]) -> List[Dict[str, str]]:
    values = _evaluate_object_fields(field_map, document, context)
    tags: List[Dict[str, str]] = []
    for name in values.get("Name") or []:
        text = _as_str(name).strip()
        if text:
            tags.append({"name": text})
    return tags


def _apply_career_length(target: Dict[str, Any], value: str) -> None:
    match = re.search(r"(\d{4})\s*-\s*(\d{4})?", value)
    if match:
        target.setdefault("career_start", match.group(1))
        if match.group(2):
            target.setdefault("career_end", match.group(2))
    elif re.fullmatch(r"\d{4}", value):
        target.setdefault("career_start", value)


SCENE_FIELD_MAP = {
    "Title": "title", "Code": "code", "Details": "details",
    "Date": "date", "Image": "image", "Director": "director",
    "Duration": "duration", "ProductionDate": "production_date",
    "Synopsis": "synopsis",
}
PERFORMER_FIELD_MAP = {
    "Name": "name", "Disambiguation": "disambiguation", "Gender": "gender",
    "Birthdate": "birthdate", "DeathDate": "death_date",
    "Country": "country", "Ethnicity": "ethnicity", "Height": "height",
    "Weight": "weight", "Measurements": "measurements",
    "HairColor": "hair_color", "EyeColor": "eye_color",
    "Tattoos": "tattoos", "Piercings": "piercings",
    "CareerStart": "career_start", "CareerEnd": "career_end",
    "PenisLength": "penis_length", "Circumcised": "circumcised",
    "Details": "details", "Image": "image",
}
GROUP_FIELD_MAP = {
    "Name": "name", "Date": "date", "Synopsis": "synopsis",
    "Director": "director", "Duration": "duration",
    "Studio": "studio", "FrontImage": "front_image",
    "BackImage": "back_image",
}
GALLERY_FIELD_MAP = {
    "Title": "title", "Details": "details", "Date": "date",
    "Photographer": "photographer", "Studio": "studio",
}


def _map_kind_fields(kind: str, section: Dict[str, Any], document: Any,
                     context: Dict[str, Any]) -> Dict[str, Any]:
    fields = section.get(kind) or {}
    result: Dict[str, Any] = {}
    base_url = context.get("source_url") or context.get("query_url") or ""
    urls_values: List[Any] = []
    if kind == "scene":
        for yaml_key, field_spec in fields.items():
            if yaml_key in ("Performers", "Tags", "Groups", "Studio", "URLs",
                            "URL"):
                continue
            target = SCENE_FIELD_MAP.get(yaml_key)
            if not target:
                continue
            value = _first(_evaluate_field(field_spec, document, context))
            if value:
                result[target] = value
        if "Studio" in fields:
            studio = _map_nested_object(fields["Studio"], document, context)
            if studio:
                result["studio"] = studio
        if "Performers" in fields:
            performers = _pair_nested_objects(fields["Performers"], document,
                                              context)
            if performers:
                result["performers"] = performers
        if "Tags" in fields:
            tags = _map_tags(fields["Tags"], document, context)
            if tags:
                result["tags"] = tags
        if "Groups" in fields:
            groups = _pair_nested_objects(fields["Groups"], document, context)
            if groups:
                result["groups"] = groups
        for key in ("URLs", "URL"):
            if key in fields:
                urls_values.extend(_evaluate_field(fields[key], document,
                                                   context))
        if urls_values:
            result["urls"] = _normalise_url_list(urls_values, base_url)
        if result.get("urls") is None:
            result.pop("urls", None)
    elif kind == "performer":
        for yaml_key, field_spec in fields.items():
            target = PERFORMER_FIELD_MAP.get(yaml_key)
            if yaml_key == "URLs" or yaml_key == "URL":
                urls_values.extend(_evaluate_field(field_spec, document,
                                                   context))
                continue
            if yaml_key == "Twitter":
                urls_values.extend(_evaluate_field(field_spec, document,
                                                   context))
                continue
            if yaml_key == "Aliases":
                value = _map_aliases(_evaluate_field(field_spec, document,
                                                     context))
                if value:
                    result[target] = value
                continue
            if yaml_key == "Images":
                images = _normalise_url_list(
                    _evaluate_field(field_spec, document, context), base_url)
                if images:
                    result["images"] = images
                continue
            if yaml_key == "Tags":
                tags = _map_tags(field_spec, document, context)
                if tags:
                    result["tags"] = tags
                continue
            if yaml_key == "CareerLength":
                value = _first(_evaluate_field(field_spec, document, context))
                if value:
                    _apply_career_length(result, value)
                continue
            if not target:
                continue
            value = _first(_evaluate_field(field_spec, document, context))
            if value:
                result[target] = value
        if urls_values:
            result["urls"] = _normalise_url_list(urls_values, base_url)
    elif kind == "gallery":
        for yaml_key, field_spec in fields.items():
            if yaml_key in ("Performers", "Tags", "Studio", "URLs", "URL"):
                continue
            target = GALLERY_FIELD_MAP.get(yaml_key)
            if not target:
                continue
            value = _first(_evaluate_field(field_spec, document, context))
            if value:
                result[target] = value
        if "Studio" in fields:
            studio = _map_nested_object(fields["Studio"], document, context)
            if studio:
                result["studio"] = studio
        if "Performers" in fields:
            performers = _pair_nested_objects(fields["Performers"], document,
                                              context)
            if performers:
                result["performers"] = performers
        if "Tags" in fields:
            tags = _map_tags(fields["Tags"], document, context)
            if tags:
                result["tags"] = tags
        for key in ("URLs", "URL"):
            if key in fields:
                urls_values.extend(_evaluate_field(fields[key], document,
                                                   context))
        if urls_values:
            result["urls"] = _normalise_url_list(urls_values, base_url)
    elif kind == "group":
        for yaml_key, field_spec in fields.items():
            if yaml_key in ("Studio", "Tags", "URLs", "URL"):
                continue
            target = GROUP_FIELD_MAP.get(yaml_key)
            if not target:
                continue
            value = _first(_evaluate_field(field_spec, document, context))
            if value:
                result[target] = value
        if "Studio" in fields:
            studio = _map_nested_object(fields["Studio"], document, context)
            if studio:
                result["studio"] = studio
        if "Tags" in fields:
            tags = _map_tags(fields["Tags"], document, context)
            if tags:
                result["tags"] = tags
        for key in ("URLs", "URL"):
            if key in fields:
                urls_values.extend(_evaluate_field(fields[key], document,
                                                   context))
        if urls_values:
            result["urls"] = _normalise_url_list(urls_values, base_url)
        for key in ("front_image", "back_image"):
            if key in result:
                result[key] = _absolute(result[key], base_url)
    return result


def _map_search_results(kind: str, section: Dict[str, Any], document: Any,
                        context: Dict[str, Any]) -> List[Dict[str, Any]]:
    fields = section.get(kind) or {}
    evaluated = _evaluate_object_fields(fields, document, context)
    base_url = context.get("source_url") or context.get("query_url") or ""
    if kind == "scene":
        titles = evaluated.get("Title") or []
        url_values = evaluated.get("URLs") or evaluated.get("URL") or []
        images = evaluated.get("Image") or []
        dates = evaluated.get("Date") or []
        count = max(len(titles), len(url_values))
        results = []
        for index in range(count):
            title = _at(titles, index)
            url = _at(url_values, index)
            if not title and not url:
                continue
            item: Dict[str, Any] = {}
            if title:
                item["title"] = title
            if url:
                item["urls"] = _normalise_url_list([url], base_url)
            image = _at(images, index)
            if image:
                item["image"] = _absolute(image, base_url)
            date = _at(dates, index)
            if date:
                item["date"] = date
            if item:
                results.append(item)
        return results
    names = evaluated.get("Name") or []
    url_values = evaluated.get("URLs") or evaluated.get("URL") or []
    images = evaluated.get("Image") or evaluated.get("Images") or []
    count = max(len(names), len(url_values))
    results = []
    for index in range(count):
        name = _at(names, index)
        url = _at(url_values, index)
        if not name and not url:
            continue
        item = {}
        if name:
            item["name"] = name
        if url:
            item["urls"] = _normalise_url_list([url], base_url)
        image = _at(images, index)
        if image:
            item["image"] = _absolute(image, base_url)
        if item:
            results.append(item)
    return results


# ---------------------------------------------------------------------------
# Action dispatch
# ---------------------------------------------------------------------------


def _section_for(spec: Dict[str, Any], block: Dict[str, Any]) -> Tuple[Any, str]:
    scraper_name = str(block.get("scraper") or "")
    action = str(block.get("action") or "")
    if action == "scrapeJson" or scraper_name in (spec.get("jsonScrapers") or {}):
        section = (spec.get("jsonScrapers") or {}).get(scraper_name)
        mode = "json"
    else:
        section = (spec.get("xPathScrapers") or {}).get(scraper_name)
        mode = "xpath"
    if not isinstance(section, dict):
        raise SpecError(f"missing scraper definition {scraper_name!r}")
    return section, mode


def _run_document_action(spec: Dict[str, Any], block: Dict[str, Any],
                         kind: str, *, target_url: str, search_text: str,
                         payload: Dict[str, Any], site: Optional[str],
                         proxy: Optional[str]) -> Any:
    section, mode = _section_for(spec, block)
    query_url = _query_url(block, target_url, search_text)
    if not query_url:
        return None
    context: Dict[str, Any] = {
        "spec": spec,
        "site": site,
        "proxy": proxy,
        "mode": mode,
        "common": section.get("common") or {},
        "query_url": query_url,
        "source_url": target_url or query_url,
        "payload": payload,
        "cache": {},
    }
    document = _fetch_document(query_url, context)
    if kind in ("scene", "performer") and (
            block.get("search") or _is_search_block(block)):
        return _map_search_results(kind, section, document, context)
    return _map_kind_fields(kind, section, document, context)


def _is_search_block(block: Dict[str, Any]) -> bool:
    return bool(block.get("_search"))


def _payload_urls(payload: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    value = payload.get("url")
    if isinstance(value, str) and value.strip():
        urls.append(value.strip())
    value = payload.get("urls")
    if isinstance(value, str) and value.strip():
        urls.append(value.strip())
    elif isinstance(value, list):
        urls.extend(str(item).strip() for item in value if item)
    # Scene fragment files can carry a URL in their metadata; ignore files.
    return urls


def _payload_title(payload: Dict[str, Any]) -> str:
    for key in ("title", "name"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _run_named(spec: Dict[str, Any], action: str, kind: str,
               payload: Dict[str, Any], site: Optional[str],
               proxy: Optional[str]) -> Any:
    blocks = _action_entries((spec.get("actions") or {}).get(action))
    if not blocks:
        return []
    search_text = _payload_title(payload)
    if not search_text:
        return []
    block = dict(blocks[0])
    block["_search"] = True
    return _run_document_action(spec, block, kind, target_url="",
                                search_text=search_text, payload=payload,
                                site=site, proxy=proxy) or []


def _run_by_url(spec: Dict[str, Any], action: str, kind: str, url: str,
                payload: Dict[str, Any], site: Optional[str],
                proxy: Optional[str]) -> Any:
    blocks = _action_entries((spec.get("actions") or {}).get(action))
    if not blocks or not url:
        return None
    block = _select_action_block(blocks, url)
    if block is None:
        return None
    return _run_document_action(spec, block, kind, target_url=url,
                                search_text="", payload=payload, site=site,
                                proxy=proxy)


def _best_search_match(results: List[Dict[str, Any]], title: str,
                       key: str = "title") -> Optional[Dict[str, Any]]:
    if not results:
        return None
    target = _SITE_NOISE_RE.sub("", str(title or "").casefold())

    def score(item: Dict[str, Any]) -> Tuple[int, int]:
        candidate = _SITE_NOISE_RE.sub(
            "", str(item.get(key) or "").casefold())
        if target and candidate == target:
            return (2, len(candidate))
        if target and (target in candidate or candidate in target):
            return (1, abs(len(candidate) - len(target)))
        return (0, -len(candidate))

    return sorted(results, key=score, reverse=True)[0]


def _fetch_full_scene(spec: Dict[str, Any], url: str, payload: Dict[str, Any],
                      site: Optional[str],
                      proxy: Optional[str]) -> Optional[Dict[str, Any]]:
    if not url:
        return None
    result = _run_by_url(spec, "sceneByURL", "scene", url, payload, site,
                         proxy)
    if isinstance(result, dict) and result:
        return result
    # Some packages only declare query-fragment URL scraping.
    blocks = _action_entries((spec.get("actions") or {}).get(
        "sceneByQueryFragment"))
    if blocks:
        block = _select_action_block(blocks, url) or blocks[0]
        result = _run_document_action(
            spec, block, "scene", target_url=url, search_text="",
            payload=payload, site=site, proxy=proxy)
        if isinstance(result, dict) and result:
            return result
    return None


def _scene_fragment(spec: Dict[str, Any], payload: Dict[str, Any],
                    site: Optional[str], proxy: Optional[str]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        result = _fetch_full_scene(spec, url, payload, site, proxy)
        if result:
            return result
    title = _payload_title(payload)
    if not title:
        return {}
    if (spec.get("actions") or {}).get("sceneByName"):
        results = _run_named(spec, "sceneByName", "scene", payload, site,
                             proxy)
        best = _best_search_match(results, title)
        if best:
            urls = best.get("urls") or []
            if urls:
                full = _fetch_full_scene(spec, urls[0], payload, site, proxy)
                if full:
                    return full
            return best
    return {}


def _performer_fragment(spec: Dict[str, Any], payload: Dict[str, Any],
                        site: Optional[str],
                        proxy: Optional[str]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        result = _run_by_url(spec, "performerByURL", "performer", url,
                             payload, site, proxy)
        if result:
            return result
    name = _payload_title(payload)
    if name and (spec.get("actions") or {}).get("performerByName"):
        results = _run_named(spec, "performerByName", "performer", payload,
                             site, proxy)
        best = _best_search_match(results, name, key="name")
        if best:
            urls = best.get("urls") or []
            if urls:
                full = _run_by_url(spec, "performerByURL", "performer",
                                   urls[0], payload, site, proxy)
                if full:
                    return full
            return best
    return {}


def _query_fragment(spec: Dict[str, Any], kind: str, payload: Dict[str, Any],
                    site: Optional[str], proxy: Optional[str]) -> Any:
    urls = _payload_urls(payload)
    action = "sceneByQueryFragment" if kind == "scene" else action_name(kind)
    blocks = _action_entries((spec.get("actions") or {}).get(action))
    if urls and blocks:
        block = _select_action_block(blocks, urls[0])
        if block is None and len(blocks) == 1:
            block = blocks[0]
        if block is not None:
            result = _run_document_action(
                spec, block, kind, target_url=urls[0], search_text="",
                payload=payload, site=site, proxy=proxy)
            if result:
                return result
    if kind == "scene":
        return _scene_fragment(spec, payload, site, proxy)
    return _performer_fragment(spec, payload, site, proxy)


def action_name(kind: str) -> str:
    return {
        "scene": "sceneByFragment",
        "performer": "performerByFragment",
        "gallery": "galleryByFragment",
        "group": "groupByURL",
    }.get(kind, kind)


def run_action(spec: Dict[str, Any], action: str, payload: Dict[str, Any], *,
               site: Optional[str] = None,
               proxy: Optional[str] = None) -> Any:
    if action == "sceneByURL":
        urls = _payload_urls(payload)
        return _run_by_url(spec, action, "scene", urls[0] if urls else "",
                           payload, site, proxy) or {}
    if action == "performerByURL":
        urls = _payload_urls(payload)
        return _run_by_url(spec, action, "performer",
                           urls[0] if urls else "", payload, site,
                           proxy) or {}
    if action == "galleryByURL":
        urls = _payload_urls(payload)
        return _run_by_url(spec, action, "gallery",
                           urls[0] if urls else "", payload, site,
                           proxy) or {}
    if action == "groupByURL":
        urls = _payload_urls(payload)
        return _run_by_url(spec, action, "group", urls[0] if urls else "",
                           payload, site, proxy) or {}
    if action == "sceneByName":
        return _run_named(spec, action, "scene", payload, site, proxy) or []
    if action == "performerByName":
        return _run_named(spec, action, "performer", payload, site,
                          proxy) or []
    if action == "sceneByFragment":
        return _scene_fragment(spec, payload, site, proxy) or {}
    if action == "sceneByQueryFragment":
        return _query_fragment(spec, "scene", payload, site, proxy) or {}
    if action == "performerByFragment":
        return _performer_fragment(spec, payload, site, proxy) or {}
    if action == "performerByQueryFragment":
        return _query_fragment(spec, "performer", payload, site, proxy) or {}
    if action == "galleryByFragment":
        for url in _payload_urls(payload):
            result = _run_by_url(spec, "galleryByURL", "gallery", url,
                                 payload, site, proxy)
            if result:
                return result
        return {}
    if action == "imageByFragment":
        for url in _payload_urls(payload):
            result = _run_by_url(spec, "imageByURL", "image", url, payload,
                                 site, proxy)
            if result:
                return result
        return {}
    raise SpecError(f"unsupported Stash action: {action}")


def run_site_cli(spec: Dict[str, Any], script_file: str, *,
                 normaliser: Optional[Any] = None,
                 site: Optional[str] = None,
                 argv: Optional[Sequence[str]] = None) -> int:
    """Run one adopted scraper's --stash JSON protocol and --index CLI."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, script_file)
    if index_result is not None:
        return index_result
    actions = sorted((spec.get("actions") or {}).keys())
    parser = argparse.ArgumentParser(
        description=f"Scrape {spec.get('name') or site} metadata.")
    parser.add_argument("--stash", required=True, choices=actions)
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    args = parser.parse_args(arguments)
    try:
        payload = json.load(sys.stdin)
    except ValueError as exc:
        print(f"error: invalid Stash input JSON: {exc}", file=sys.stderr)
        return 1
    if not isinstance(payload, dict):
        print("error: Stash input must be a JSON object", file=sys.stderr)
        return 1
    is_search = args.stash in ("sceneByName", "performerByName")
    try:
        result = run_action(spec, args.stash, payload, site=site,
                            proxy=args.proxy)
    except Exception as exc:
        print(f"error: operation {args.stash} failed: {exc}", file=sys.stderr)
        result = None
    if result is None:
        result = [] if is_search else {}
    if normaliser is not None:
        result = normaliser(result)
    print(json.dumps(result, ensure_ascii=False))
    return 0

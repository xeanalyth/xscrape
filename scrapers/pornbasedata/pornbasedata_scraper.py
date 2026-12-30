#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for PornBaseData (Wikibase / EntityData JSON)."""

from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.cli import run_stash_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.index import run_index_cli
from xscrape_common.web import WebError, get_json

BASE = "https://pornbasedata.com"
API_URL = BASE + "/w/api.php"
SITE_HOSTS = {"pornbasedata.com", "www.pornbasedata.com"}
ENTITY_PATH_RE = re.compile(
    r"/wiki/(?:Special:EntityData/)?(Q\d+)(?:\.[A-Za-z0-9]+)?/?$", re.I)
ENTITY_PATH_ALT_RE = re.compile(r"/entity/(Q\d+)/?$", re.I)

# Property identifiers used by PornBaseData.
PROP_IMAGE = "P470"
PROP_STANDARD_IMAGE = "P18"  # image on Wikidata; only used when value is image-like
PROP_BIRTHDATE = "P9"
PROP_DEATHDATE = "P247"
PROP_HEIGHT = "P156"
PROP_WEIGHT = "P159"
PROP_CAREER = "P153"
PROP_HAIR = "P162"
PROP_EYES = "P386"
PROP_ETHNICITY = "P136"
PROP_COUNTRY = "P131"
PROP_INSTAGRAM = "P349"
PROP_TWITTER = "P137"

LABEL_PROPERTIES = {
    "hair_color": PROP_HAIR,
    "eye_color": PROP_EYES,
    "ethnicity": PROP_ETHNICITY,
    "country": PROP_COUNTRY,
}
DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
YEAR_RE = re.compile(r"(\d{4})")


def _normalise_url(url: Any) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def entity_id_from_url(url: Any) -> str:
    text = _normalise_url(url)
    if not text:
        return ""
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return ""
    host = (parsed.hostname or "").lower()
    if host not in SITE_HOSTS:
        return ""
    for pattern in (ENTITY_PATH_RE, ENTITY_PATH_ALT_RE):
        match = pattern.search(parsed.path)
        if match:
            return "Q" + match.group(1)[1:]
    return ""


def is_site_url(url: Any) -> bool:
    try:
        host = (urllib.parse.urlsplit(
            _normalise_url(url)).hostname or "").lower()
    except ValueError:
        return False
    return host in SITE_HOSTS


def is_performer_url(url: Any) -> bool:
    return bool(entity_id_from_url(url))


def entity_api_url(qid: str) -> str:
    query = urllib.parse.urlencode({
        "action": "wbgetentities",
        "ids": qid,
        "props": "labels|aliases|descriptions|claims",
        "format": "json",
    })
    return f"{API_URL}?{query}"


def entity_data_url(qid: str) -> str:
    return f"{BASE}/wiki/Special:EntityData/{qid}.json"


def labels_api_url(qids: Iterable[str]) -> str:
    query = urllib.parse.urlencode({
        "action": "wbgetentities",
        "ids": "|".join(sorted(set(qids))),
        "props": "labels",
        "format": "json",
    })
    return f"{API_URL}?{query}"


def _select_entity(payload: Any, qid: str = "") -> Optional[Dict[str, Any]]:
    if isinstance(payload, dict):
        entities = payload.get("entities")
        if isinstance(entities, dict):
            if qid and isinstance(entities.get(qid), dict):
                return entities[qid]
            for value in entities.values():
                if isinstance(value, dict) and "missing" not in value:
                    return value
            return None
        if "claims" in payload or "labels" in payload:
            return payload
    return None


def _entity_qid(entity: Dict[str, Any], fallback: str = "") -> str:
    value = str(entity.get("id") or fallback or "").strip()
    return value if re.fullmatch(r"Q\d+", value) else ""


def _claim_values(entity: Dict[str, Any], prop: str) -> List[Any]:
    claims = (entity.get("claims") or {}).get(prop) or []
    if not isinstance(claims, list):
        return []
    usable = [c for c in claims
              if isinstance(c, dict) and c.get("rank") != "deprecated"]
    preferred = [c for c in usable if c.get("rank") == "preferred"]
    if preferred:
        usable = preferred
    values: List[Any] = []
    for claim in usable:
        snak = claim.get("mainsnak") or {}
        if snak.get("snaktype") != "value":
            continue
        datavalue = snak.get("datavalue") or {}
        if "value" in datavalue:
            values.append(datavalue.get("value"))
    return values


def _label(entity: Dict[str, Any], language: str = "en") -> str:
    labels = entity.get("labels") or {}
    if not isinstance(labels, dict):
        return ""
    entry = labels.get(language)
    if isinstance(entry, dict) and str(entry.get("value") or "").strip():
        return str(entry["value"]).strip()
    for entry in labels.values():
        if isinstance(entry, dict) and str(entry.get("value") or "").strip():
            return str(entry["value"]).strip()
    return ""


def _aliases(entity: Dict[str, Any]) -> str:
    aliases = entity.get("aliases") or {}
    if not isinstance(aliases, dict):
        return ""
    entries = aliases.get("en")
    if not isinstance(entries, list) or not entries:
        for language_entries in aliases.values():
            if isinstance(language_entries, list) and language_entries:
                entries = language_entries
                break
    values: List[str] = []
    for item in entries or []:
        if isinstance(item, dict):
            value = str(item.get("value") or "").strip()
            if value and value not in values:
                values.append(value)
    return ", ".join(values)


def _item_id(value: Any) -> str:
    if isinstance(value, dict):
        raw_id = str(value.get("id") or "").strip()
        if re.fullmatch(r"Q\d+", raw_id):
            return raw_id
        numeric = value.get("numeric-id")
        if isinstance(numeric, int):
            return f"Q{numeric}"
        if isinstance(numeric, str) and numeric.isdigit():
            return f"Q{numeric}"
    if isinstance(value, str) and re.fullmatch(r"Q\d+", value.strip()):
        return value.strip()
    return ""


def referenced_label_ids(entity: Dict[str, Any]) -> List[str]:
    ids: List[str] = []
    for prop in LABEL_PROPERTIES.values():
        for value in _claim_values(entity, prop):
            qid = _item_id(value)
            if qid and qid not in ids:
                ids.append(qid)
    return ids


def _parse_time(value: Any) -> str:
    if not isinstance(value, dict):
        return ""
    raw = str(value.get("time") or "")
    match = DATE_RE.search(raw)
    if match and int(match.group(2)) > 0 and int(match.group(3)) > 0:
        return match.group(0)
    return ""


def _years_from_time(value: Any) -> List[str]:
    if not isinstance(value, dict):
        return []
    raw = str(value.get("time") or "")
    return YEAR_RE.findall(raw)


def _career_years(entity: Dict[str, Any]) -> List[str]:
    years: List[str] = []
    for value in _claim_values(entity, PROP_CAREER):
        years.extend(_years_from_time(value))
    return years


def _number_amount(value: Any, *, integer: bool = False) -> str:
    if not isinstance(value, dict):
        return ""
    amount = str(value.get("amount") or "").strip().lstrip("+")
    if not amount:
        return ""
    try:
        number = float(amount)
    except ValueError:
        return amount
    if integer:
        return str(int(round(number)))
    if number.is_integer():
        return str(int(number))
    return str(number)


def _string_values(entity: Dict[str, Any], prop: str) -> List[str]:
    values: List[str] = []
    for value in _claim_values(entity, prop):
        if isinstance(value, dict):
            text = value.get("text") or value.get("value")
        else:
            text = value
        if isinstance(text, str) and text.strip():
            values.append(text.strip())
    return values


def _image_url(filename: str) -> str:
    text = str(filename or "").strip()
    if not text:
        return ""
    if text.lower().startswith("file:"):
        text = text[5:].strip()
    if re.match(r"https?://", text, re.I):
        return text
    if text.startswith("//"):
        return "https:" + text
    return f"{BASE}/wiki/Special:Redirect/file/{urllib.parse.quote(text, safe='')}"


def _image_urls(entity: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for value in _string_values(entity, PROP_IMAGE):
        url = _image_url(value)
        if url and url not in urls:
            urls.append(url)
    for value in _string_values(entity, PROP_STANDARD_IMAGE):
        if not re.search(r"\.(?:jpe?g|png|gif|webp|svg)$", value, re.I):
            continue
        url = _image_url(value)
        if url and url not in urls:
            urls.append(url)
    return urls


def _social_urls(entity: Dict[str, Any]) -> List[str]:
    urls: List[str] = []
    for handle in _string_values(entity, PROP_INSTAGRAM):
        username = handle.lstrip("@").strip()
        if not username:
            continue
        if re.match(r"https?://", username, re.I):
            url = username
        else:
            url = f"https://www.instagram.com/{username}"
        if url not in urls:
            urls.append(url)
    for handle in _string_values(entity, PROP_TWITTER):
        username = handle.lstrip("@").strip()
        if not username:
            continue
        if re.match(r"https?://", username, re.I):
            url = username
        else:
            url = f"https://twitter.com/{username}"
        if url not in urls:
            urls.append(url)
    return urls


def parse_entity(payload: Any, qid: str = "",
                 labels: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    entity = _select_entity(payload, qid)
    if entity is None:
        return {}
    label_map = labels or {}
    entity_qid = _entity_qid(entity, qid)
    result: Dict[str, Any] = {}
    name = _label(entity)
    if name:
        result["name"] = name
    aliases = _aliases(entity)
    if aliases:
        result["aliases"] = aliases
    if entity_qid:
        result["urls"] = [f"{BASE}/wiki/{entity_qid}"]
    images = _image_urls(entity)
    if images:
        result["images"] = images
        result["image"] = images[0]
    birth_values = _claim_values(entity, PROP_BIRTHDATE)
    birthdate = _parse_time(birth_values[0]) if birth_values else ""
    if birthdate:
        result["birthdate"] = birthdate
    death_values = _claim_values(entity, PROP_DEATHDATE)
    death_date = _parse_time(death_values[0]) if death_values else ""
    if death_date:
        result["death_date"] = death_date
    height_values = _claim_values(entity, PROP_HEIGHT)
    if height_values:
        height = _number_amount(height_values[0], integer=True)
        if height:
            result["height"] = height
    weight_values = _claim_values(entity, PROP_WEIGHT)
    if weight_values:
        weight = _number_amount(weight_values[0])
        if weight:
            result["weight"] = weight
    career_years = _career_years(entity)
    if career_years:
        result["career_start"] = career_years[0]
        if len(career_years) > 1:
            result["career_end"] = career_years[-1]
    result["gender"] = "Male"
    for field, prop in LABEL_PROPERTIES.items():
        for value in _claim_values(entity, prop):
            if field == "country" and isinstance(value, dict):
                # Some imports store a plain label string.
                text = value.get("text")
                if text:
                    result[field] = str(text).strip()
                    break
            ref_id = _item_id(value)
            if ref_id and label_map.get(ref_id):
                result[field] = label_map[ref_id]
                break
            if isinstance(value, str) and value.strip():
                result[field] = value.strip()
                break
    social = _social_urls(entity)
    if social:
        result.setdefault("urls", [])
        for url in social:
            if url not in result["urls"]:
                result["urls"].append(url)
    return result


def label_map_from_payload(payload: Any) -> Dict[str, str]:
    labels: Dict[str, str] = {}
    if not isinstance(payload, dict):
        return labels
    entities = payload.get("entities")
    if not isinstance(entities, dict):
        return labels
    for qid, entity in entities.items():
        if not isinstance(entity, dict):
            continue
        label = _label(entity)
        if label:
            labels[qid] = label
    return labels


def fetch_labels(qids: Iterable[str]) -> Dict[str, str]:
    ids = [qid for qid in qids if qid]
    if not ids:
        return {}
    try:
        return label_map_from_payload(
            get_json(labels_api_url(ids), site="pornbasedata"))
    except WebError:
        return {}


def fetch_entity_payload(qid: str) -> Any:
    try:
        return get_json(entity_api_url(qid), site="pornbasedata")
    except WebError:
        return get_json(entity_data_url(qid), site="pornbasedata")


def fetch_performer(url: str) -> Dict[str, Any]:
    qid = entity_id_from_url(url)
    if not qid:
        return {}
    try:
        payload = fetch_entity_payload(qid)
    except WebError:
        return {}
    entity = _select_entity(payload, qid)
    if entity is None:
        return {}
    labels = fetch_labels(referenced_label_ids(entity))
    return parse_entity(payload, qid, labels)


def _urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(v).strip() for v in value if str(v).strip())
    return values


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _urls(payload):
        if is_performer_url(url):
            performer = fetch_performer(url)
            if performer:
                return performer
    return {}


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv: Optional[List[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "performerByURL": lambda p: fetch_performer(
            str(p.get("url") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())

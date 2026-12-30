#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Wikidata performer records."""

from __future__ import annotations

import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.cli import run_stash_cli
from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.titles import pick_best
from xscrape_common.web import WebError, clean_text, get_json

BASE = "https://www.wikidata.org"
ENTITY_DATA_URL = BASE + "/wiki/Special:EntityData/{qid}.json"
LABEL_API_URL = BASE + "/w/api.php"
SPARQL_URL = "https://query.wikidata.org/sparql"
WIKIPEDIA_API_URL = "https://en.wikipedia.org/w/api.php"
SITE = "wikidata"
HEADERS = {
    "User-Agent": (
        "Stash Scraper (https://github.com/stashapp/CommunityScrapers/; ) "
        "generic-library/0.0"
    ),
}
SPARQL_HEADERS = dict(HEADERS, Accept="application/sparql-results+json")
SEARCH_QUERY_TEMPLATE = """SELECT DISTINCT ?pornographic_actor ?pornographic_actorLabel WHERE {
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul". }
  ?pornographic_actor wdt:P106 wd:Q488111;
                    rdfs:label ?label.
  FILTER(LANG(?label) IN ("en", "mul")).
  FILTER(STRSTARTS(lcase(?label), lcase("{query}")))
}"""
GENDER_MAP = {
    "female": "Female",
    "male": "Male",
    "non-binary": "Non-Binary",
    "nonbinary": "Non-Binary",
    "transgender female": "Transgender Female",
    "trans woman": "Transgender Female",
    "transgender male": "Transgender Male",
    "trans man": "Transgender Male",
}
REFERENCE_PROPERTIES = ("P21", "P1884", "P1340", "P172", "P27")


def _normalise(url: str) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def qid_from_url(url: str) -> str:
    text = _normalise(url)
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").lower()
    if host not in ("wikidata.org", "www.wikidata.org"):
        return ""
    path = parts.path or ""
    match = re.search(r"(?:^|/)(Q\d+)(?:\.json)?/?$", path)
    return match.group(1) if match else ""


def _claim_values(entity: Mapping[str, Any],
                  prop: str) -> List[Any]:
    claims = (entity.get("claims") or {}).get(prop) or []
    values: List[Any] = []
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        snak = claim.get("mainsnak") or {}
        if snak.get("snaktype") not in (None, "value"):
            continue
        datavalue = snak.get("datavalue") or {}
        if "value" in datavalue:
            values.append(datavalue.get("value"))
    return values


def _first_claim_value(entity: Mapping[str, Any], prop: str) -> Any:
    values = _claim_values(entity, prop)
    return values[0] if values else None


def _label_value(labels: Any) -> str:
    if not isinstance(labels, dict):
        return ""
    for language in ("en", "mul"):
        item = labels.get(language)
        if isinstance(item, dict) and item.get("value"):
            return clean_text(item.get("value"))
    for item in labels.values():
        if isinstance(item, dict) and item.get("value"):
            return clean_text(item.get("value"))
    return ""


def _first_entity(data: Any) -> Dict[str, Any]:
    if not isinstance(data, dict):
        return {}
    entities = data.get("entities")
    if not isinstance(entities, dict):
        return {}
    for entity in entities.values():
        if isinstance(entity, dict) and not entity.get("missing"):
            return entity
    return {}


def _entity_id(value: Any) -> str:
    if isinstance(value, dict):
        entity_id = str(value.get("id") or "").strip()
        if entity_id.startswith("Q"):
            return entity_id
        numeric = value.get("numeric-id")
        if numeric is not None:
            return "Q{}".format(numeric)
    if isinstance(value, str):
        match = re.search(r"(Q\d+)", value)
        if match:
            return match.group(1)
    return ""


def referenced_qids(entity: Mapping[str, Any]) -> List[str]:
    qids: List[str] = []
    for prop in REFERENCE_PROPERTIES:
        value = _first_claim_value(entity, prop)
        qid = _entity_id(value)
        if qid and qid not in qids:
            qids.append(qid)
    return qids


def _resolved_label(entity: Mapping[str, Any], prop: str,
                    labels: Mapping[str, str]) -> str:
    qid = _entity_id(_first_claim_value(entity, prop))
    if not qid:
        return ""
    return clean_text(labels.get(qid) or "")


def _quantity_value(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("amount")
    if value is None:
        return ""
    text = str(value).strip().lstrip("+")
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return ""
    if number.is_integer():
        return str(int(number))
    return ("{:.4f}".format(number)).rstrip("0").rstrip(".")


def _time_date(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("time")
    match = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(value or ""))
    if not match:
        return ""
    year, month, day = match.groups()
    if month == "00" or day == "00":
        return ""
    return "{}-{}-{}".format(year, month, day)


def _time_years(value: Any) -> List[str]:
    if isinstance(value, dict):
        value = value.get("time")
    return re.findall(r"\b(1[89]\d{2}|20\d{2})\b", str(value or ""))


def _commons_file_url(filename: str) -> str:
    encoded = urllib.parse.quote(str(filename or ""), safe="")
    if not encoded:
        return ""
    return (
        "https://commons.wikimedia.org/wiki/Special:Redirect/file/"
        + encoded
    )


def _social_urls(entity: Mapping[str, Any], prop: str,
                 base: str) -> List[str]:
    urls: List[str] = []
    for value in _claim_values(entity, prop):
        if isinstance(value, list):
            values = value
        else:
            values = [value]
        for item in values:
            handle = str(item or "").strip()
            if not handle:
                continue
            if handle.startswith("http://") or handle.startswith("https://"):
                url = handle
            else:
                url = base + handle.lstrip("@/")
            if url and url not in urls:
                urls.append(url)
    return urls


def parse_entity(data: Any,
                 labels: Optional[Mapping[str, str]] = None,
                 extract: str = "") -> Dict[str, Any]:
    entity = _first_entity(data)
    if not entity:
        return {}
    name = _label_value(entity.get("labels"))
    if not name:
        return {}
    label_map = labels or {}
    result: Dict[str, Any] = {"name": name}

    aliases_by_lang = entity.get("aliases") or {}
    alias_values = aliases_by_lang.get("en") if isinstance(
        aliases_by_lang, dict) else []
    if not alias_values and isinstance(aliases_by_lang, dict):
        alias_values = aliases_by_lang.get("mul") or []
    aliases: List[str] = []
    for alias in alias_values or []:
        if isinstance(alias, dict):
            text = clean_text(alias.get("value"))
            if text and text not in aliases:
                aliases.append(text)
    if aliases:
        result["aliases"] = ", ".join(aliases)

    images: List[str] = []
    for value in _claim_values(entity, "P18"):
        if isinstance(value, str):
            image = _commons_file_url(value)
            if image and image not in images:
                images.append(image)
    if images:
        result["images"] = images

    weight = _quantity_value(_first_claim_value(entity, "P2067"))
    if weight:
        result["weight"] = weight
    height = _quantity_value(_first_claim_value(entity, "P2048"))
    if height:
        result["height"] = height

    birthdate = _time_date(_first_claim_value(entity, "P569"))
    if birthdate:
        result["birthdate"] = birthdate
    death_date = _time_date(_first_claim_value(entity, "P570"))
    if death_date:
        result["death_date"] = death_date

    career_years: List[str] = []
    for value in _claim_values(entity, "P2031"):
        for year in _time_years(value):
            if year not in career_years:
                career_years.append(year)
    if career_years:
        result["career_start"] = career_years[0]
        if len(career_years) > 1:
            result["career_end"] = career_years[-1]

    gender_label = _resolved_label(entity, "P21", label_map)
    if gender_label:
        result["gender"] = GENDER_MAP.get(gender_label.casefold(),
                                          gender_label)
    hair_color = _resolved_label(entity, "P1884", label_map)
    if hair_color:
        result["hair_color"] = hair_color
    eye_color = _resolved_label(entity, "P1340", label_map)
    if eye_color:
        result["eye_color"] = eye_color
    ethnicity = _resolved_label(entity, "P172", label_map)
    if ethnicity:
        result["ethnicity"] = ethnicity
    country = _resolved_label(entity, "P27", label_map)
    if country:
        result["country"] = country

    entity_id = str(entity.get("id") or "").strip()
    urls: List[str] = []
    if entity_id.startswith("Q"):
        urls.append(BASE + "/wiki/" + entity_id)
    for url in _social_urls(entity, "P2003", "https://www.instagram.com/"):
        if url not in urls:
            urls.append(url)
    for url in _social_urls(entity, "P2002", "https://twitter.com/"):
        if url not in urls:
            urls.append(url)
    if urls:
        result["urls"] = urls

    if extract:
        result["details"] = str(extract).strip()
    return result


def resolve_labels(qids: Iterable[str]) -> Dict[str, str]:
    wanted = sorted({qid for qid in qids if qid})
    if not wanted:
        return {}
    params = {
        "action": "wbgetentities",
        "ids": "|".join(wanted),
        "props": "labels",
        "languages": "en|mul",
        "format": "json",
    }
    url = LABEL_API_URL + "?" + urllib.parse.urlencode(params)
    try:
        data = get_json(url, site=SITE, headers=HEADERS)
    except WebError:
        return {}
    labels: Dict[str, str] = {}
    entities = (data or {}).get("entities") if isinstance(data, dict) else {}
    if isinstance(entities, dict):
        for qid, entity in entities.items():
            if not isinstance(entity, dict):
                continue
            label = _label_value(entity.get("labels"))
            if label:
                labels[qid] = label
    return labels


def fetch_wikipedia_extract(title: str) -> str:
    text = clean_text(title)
    if not text:
        return ""
    params = {
        "action": "query",
        "origin": "*",
        "prop": "extracts",
        "explaintext": "",
        "titles": text,
        "format": "json",
    }
    url = WIKIPEDIA_API_URL + "?" + urllib.parse.urlencode(params)
    try:
        data = get_json(url, site=SITE, headers=HEADERS)
    except WebError:
        return ""
    pages = ((data or {}).get("query") or {}).get("pages") if isinstance(
        data, dict) else {}
    if not isinstance(pages, dict):
        return ""
    for page in pages.values():
        if isinstance(page, dict) and page.get("extract"):
            return str(page["extract"]).strip()
    return ""


def fetch_performer_url(url: str) -> Dict[str, Any]:
    qid = qid_from_url(url)
    if not qid:
        return {}
    try:
        data = get_json(
            ENTITY_DATA_URL.format(qid=qid), site=SITE, headers=HEADERS)
    except WebError:
        return {}
    entity = _first_entity(data)
    if not entity:
        return {}
    labels = resolve_labels(referenced_qids(entity))
    sitelinks = entity.get("sitelinks") or {}
    enwiki = sitelinks.get("enwiki") if isinstance(sitelinks, dict) else {}
    title = enwiki.get("title") if isinstance(enwiki, dict) else ""
    extract = fetch_wikipedia_extract(title) if title else ""
    return parse_entity(data, labels=labels, extract=extract)


def parse_search_results(data: Any) -> List[Dict[str, Any]]:
    bindings = ((data or {}).get("results") or {}).get("bindings") \
        if isinstance(data, dict) else []
    results: List[Dict[str, Any]] = []
    seen = set()
    for row in bindings or []:
        if not isinstance(row, dict):
            continue
        uri = str((row.get("pornographic_actor") or {}).get("value") or "")
        label = clean_text(
            (row.get("pornographic_actorLabel") or {}).get("value"))
        if not uri or not label:
            continue
        match = re.search(r"(Q\d+)$", uri)
        if match:
            url = BASE + "/wiki/" + match.group(1)
        else:
            url = uri.replace("http://", "https://", 1)
        if url in seen:
            continue
        seen.add(url)
        results.append({"name": label, "urls": [url]})
    return results


def search_performers(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    text = str(query or "").strip()
    if not text:
        return []
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    sparql = SEARCH_QUERY_TEMPLATE.replace("{query}", escaped)
    params = {"query": sparql, "format": "json"}
    url = SPARQL_URL + "?" + urllib.parse.urlencode(params)
    try:
        data = get_json(url, site=SITE, headers=SPARQL_HEADERS)
    except WebError:
        return []
    return parse_search_results(data)[:max(1, limit)]


def _payload_urls(payload: Dict[str, Any]) -> List[str]:
    values: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            values.append(value.strip())
        elif isinstance(value, list):
            values.extend(str(item).strip() for item in value
                          if str(item).strip())
    return values


def performer_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in _payload_urls(payload):
        if qid_from_url(url):
            performer = fetch_performer_url(url)
            if performer:
                return performer
    query = str(payload.get("name") or payload.get("title")
                or payload.get("query") or "").strip()
    if not query:
        return {}
    results = search_performers(query)
    best = pick_best(results, query, keys=("name", "title"))
    if not best:
        return {}
    url = (best.get("urls") or [""])[0]
    if url:
        performer = fetch_performer_url(url)
        if performer:
            return performer
    return best if best.get("name") else {}


def _stash_result(value: Any) -> Any:
    return _normalise_stash_result(value)


def main(argv=None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result
    handlers = {
        "performerByURL": lambda p: fetch_performer_url(
            str(p.get("url") or "")),
        "performerByName": lambda p: search_performers(
            str(p.get("name") or p.get("query") or "")),
        "performerByFragment": performer_fragment,
    }
    return run_stash_cli(handlers, script_file=__file__,
                         search_actions=("performerByName",),
                         normaliser=_stash_result, argv=arguments)


if __name__ == "__main__":
    raise SystemExit(main())

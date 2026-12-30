#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for Pornopedia performer pages via the MediaWiki API."""

from __future__ import annotations

import datetime as dt
import re
import sys
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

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
from xscrape_common.web import (
    WebError, absolute_url, clean_text, first_attr, first_text, get_json,
    parse_html,
)

BASE = "https://en.pornopedia.com"
API_URL = BASE + "/w/api.php"
SITE_SUFFIX = "pornopedia.com"
NAMESPACES = {
    "special", "file", "image", "category", "template", "help", "talk",
    "user", "user talk", "mediawiki", "module", "portal", "draft",
}
DATE_RE = re.compile(
    r"\b(?:(\w+)\s+(\d{1,2}),?\s+(\d{4})|(\d{1,2})\s+(\w+)\s+(\d{4})|"
    r"(\d{4})-(\d{2})-(\d{2}))\b")


def _normalise_url(url: Any) -> str:
    text = str(url or "").strip()
    if text and "://" not in text:
        text = "https://" + text.lstrip("/")
    return text


def _host(url: Any) -> str:
    try:
        return (urllib.parse.urlsplit(_normalise_url(url)).hostname
                or "").lower()
    except ValueError:
        return ""


def is_site_url(url: Any) -> bool:
    host = _host(url)
    return host == SITE_SUFFIX or host.endswith("." + SITE_SUFFIX)


def _wiki_title(url: Any) -> str:
    if not is_site_url(url):
        return ""
    try:
        path = urllib.parse.urlsplit(_normalise_url(url)).path
    except ValueError:
        return ""
    prefix = "/wiki/"
    if not path.startswith(prefix):
        return ""
    title = urllib.parse.unquote(path[len(prefix):]).strip("/")
    if not title:
        return ""
    namespace = title.split(":", 1)[0].casefold() if ":" in title else ""
    if namespace in NAMESPACES:
        return ""
    return title.replace("_", " ")


def is_performer_url(url: Any) -> bool:
    return bool(_wiki_title(url))


def _api_host(url: Any) -> str:
    host = _host(url)
    if not host or host == SITE_SUFFIX or host.startswith("www."):
        return "en.pornopedia.com"
    return host


def canonical_url(url: Any, title: str = "") -> str:
    host = _api_host(url)
    page_title = title or _wiki_title(url)
    if not page_title:
        return _normalise_url(url)
    slug = urllib.parse.quote(page_title.replace(" ", "_"), safe="()_,-")
    return f"https://{host}/wiki/{slug}"


def api_url(url: Any, title: str = "") -> str:
    page_title = title or _wiki_title(url)
    host = _api_host(url)
    query = urllib.parse.urlencode({
        "action": "parse",
        "page": page_title,
        "prop": "text|categories",
        "format": "json",
        "formatversion": "2",
    })
    return f"https://{host}/w/api.php?{query}"


def _parse_date(value: Any) -> str:
    text = clean_text(value)
    if not text:
        return ""
    match = DATE_RE.search(text)
    if not match:
        return ""
    if match.group(1):
        month_day_year = f"{match.group(1)} {match.group(2)} {match.group(3)}"
        for fmt in ("%B %d %Y", "%b %d %Y"):
            try:
                return dt.datetime.strptime(
                    month_day_year, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    if match.group(4):
        day_month_year = f"{match.group(4)} {match.group(5)} {match.group(6)}"
        for fmt in ("%d %B %Y", "%d %b %Y"):
            try:
                return dt.datetime.strptime(
                    day_month_year, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    if match.group(7):
        return f"{match.group(7)}-{match.group(8)}-{match.group(9)}"
    return ""


def _parse_height(value: Any) -> str:
    text = clean_text(value).replace(",", ".")
    if not text:
        return ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)))))
    match = re.search(r"(\d)[.](\d{1,2})\s*m\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1) + "." + match.group(2)) * 100)))
    match = re.search(
        r"(\d+)\s*(?:ft|feet|')\s*(\d+)?\s*(?:in|inch|\")?", text, re.I)
    if match:
        feet = int(match.group(1))
        inches = int(match.group(2) or 0)
        return str(int(round((feet * 12 + inches) * 2.54)))
    match = re.search(r"\d+(?:\.\d+)?", text)
    if match:
        number = float(match.group(0))
        if number < 3:
            number *= 100
        return str(int(round(number)))
    return ""


def _parse_weight(value: Any) -> str:
    text = clean_text(value).replace(",", ".")
    if not text:
        return ""
    match = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)))))
    match = re.search(r"(\d+(?:\.\d+)?)\s*lb\b", text, re.I)
    if match:
        return str(int(round(float(match.group(1)) * 0.45359237)))
    match = re.search(r"\d+(?:\.\d+)?", text)
    if match:
        return str(int(round(float(match.group(0)))))
    return ""


def _parse_measurements(value: Any) -> str:
    text = clean_text(value)
    match = re.search(r"(\d+-\d+-\d+)", text)
    return match.group(1) if match else ""


def _normalise_image(value: Any, base_url: str = BASE) -> str:
    url = absolute_url(base_url, str(value or "").strip())
    if not url or "Photo_needed" in url:
        return ""
    # Infobox thumbnails live under /thumb/ and end in /NNNpx-name.
    url = url.replace("/thumb/", "/")
    url = re.sub(r"/\d+px-[^/?#]+(?=([?#]|$))", "", url)
    return url


def _row_label(value: Any) -> str:
    return clean_text(value).rstrip(":").strip().casefold()


def _infobox_rows(table: Any) -> Dict[str, str]:
    rows: Dict[str, str] = {}
    if table is None:
        return rows
    for row in table.xpath(".//tr"):
        cells = row.xpath("./th|./td")
        if len(cells) < 2:
            continue
        label = _row_label(cells[0].text_content())
        value = clean_text(" ".join(cell.text_content() for cell in cells[1:]))
        if label and value and label not in rows:
            rows[label] = value
    return rows


def _row(rows: Dict[str, str], *names: str) -> str:
    for name in names:
        value = rows.get(name.casefold())
        if value:
            return value
    return ""


def _normalise_gender(value: Any) -> str:
    text = clean_text(value).casefold()
    if not text:
        return ""
    if "trans" in text or "shemale" in text:
        if any(word in text for word in ("female", "woman", "actress")):
            return "Transgender Female"
        return "Transgender Male"
    if text in {"non-binary", "nonbinary", "non binary"}:
        return "Non-Binary"
    if text == "intersex":
        return "Intersex"
    if any(word in text for word in ("female", "woman", "girl", "actress")):
        return "Female"
    if any(word in text for word in ("male", "man", "boy", "actor")):
        return "Male"
    return clean_text(value).title()


def _category_names(tree: Any, categories: Optional[List[Any]]) -> List[str]:
    names: List[str] = []
    for item in categories or []:
        if isinstance(item, dict):
            value = item.get("category") or item.get("name")
        else:
            value = item
        if value:
            names.append(str(value).replace("_", " "))
    if tree is not None:
        for value in tree.xpath(
                "//div[@id='catlinks']//a/@title|"
                "//div[@id='catlinks']//a/text()"):
            text = clean_text(value)
            if text.startswith("Category:"):
                text = text.split(":", 1)[1]
            if text:
                names.append(text.replace("_", " "))
    return names


def _infer_gender(categories: List[str], rows: Dict[str, str]) -> str:
    joined = " ".join(categories).casefold()
    if re.search(r"\b(transgender|transsexual|trans|shemale)\b", joined):
        if re.search(r"\b(women|woman|female|actress|actresses)\b", joined):
            return "Transgender Female"
        return "Transgender Male"
    if re.search(r"\b(women|woman|female|actress|actresses|girls)\b", joined):
        return "Female"
    if re.search(r"\b(men|man|male|actor|actors|guys)\b", joined):
        return "Male"
    if _row(rows, "Bra size"):
        return "Female"
    occupation = _row(rows, "Occupation").casefold()
    if "actress" in occupation:
        return "Female"
    if re.search(r"\bactor\b", occupation):
        return "Male"
    return ""


def parse_performer(markup: str, url: str = "", *,
                    name_hint: str = "",
                    categories: Optional[List[Any]] = None) -> Dict[str, Any]:
    tree = parse_html(markup)
    if tree is None:
        return {}
    table = None
    for candidate in tree.xpath("//table[contains(@class,'infobox')]"):
        table = candidate
        break
    if table is None:
        for candidate in tree.xpath("//table[contains(@class,'biography')]"):
            table = candidate
            break
    rows = _infobox_rows(table)
    name = first_text(tree, [
        "//h1[@id='firstHeading']",
        "//h1",
    ])
    if not name and table is not None:
        name = first_text(table, [
            ".//th[contains(@class,'infobox-above')]",
            ".//*[contains(@class,'infobox-above')]",
            ".//*[contains(@class,'fn')]",
        ])
    if not name:
        name = clean_text(name_hint)
    if not name:
        return {}
    result: Dict[str, Any] = {"name": name}
    canonical = first_attr(tree, [
        '//meta[@property="og:url"]/@content',
        '//link[@rel="canonical"]/@href',
    ])
    if not canonical:
        canonical = canonical_url(url, name_hint or name)
    if canonical:
        result["urls"] = [canonical]
    birthdate = _parse_date(_row(rows, "Date of birth", "Birthdate"))
    if birthdate:
        result["birthdate"] = birthdate
    death_date = _parse_date(_row(rows, "Date of death", "Deathdate"))
    if death_date:
        result["death_date"] = death_date
    country = _row(rows, "Nationality", "Country")
    if not country:
        place = _row(rows, "Place of birth", "Birthplace")
        if "," in place:
            country = place.rsplit(",", 1)[-1].strip()
    if country:
        result["country"] = country
    measurements = _parse_measurements(_row(rows, "Measurements"))
    if not measurements:
        measurements = clean_text(_row(rows, "Bra size"))
    if measurements:
        result["measurements"] = measurements
    eye_color = _row(rows, "Eye color", "Eyes")
    if eye_color and eye_color.casefold() != "unknown":
        result["eye_color"] = eye_color
    hair_color = _row(rows, "Hair color", "Hair")
    if hair_color and hair_color.casefold() != "unknown":
        result["hair_color"] = hair_color
    ethnicity = _row(rows, "Ethnicity")
    if ethnicity and ethnicity.casefold() != "unknown":
        result["ethnicity"] = ethnicity
    height = _parse_height(_row(rows, "Height"))
    if height:
        result["height"] = height
    weight = _parse_weight(_row(rows, "Weight"))
    if weight:
        result["weight"] = weight
    aliases = _row(rows, "Alias(es)", "Aliases", "Alias")
    if aliases:
        result["aliases"] = aliases
    gender = _normalise_gender(_row(rows, "Gender", "Sex"))
    if not gender:
        gender = _infer_gender(_category_names(tree, categories), rows)
    if gender:
        result["gender"] = gender
    images: List[str] = []
    if table is not None:
        sources = table.xpath(
            ".//td[contains(@class,'infobox-image')]//img/@src")
        if not sources:
            sources = [
                src for src in table.xpath(
                    ".//img[not(contains(@src,'Photo_needed'))]/@src")
                if not re.search(
                    r"/(?:20px|25px|30px|40px|50px)-", str(src))
            ]
        for src in sources:
            url_value = _normalise_image(src, url or BASE)
            if url_value and url_value not in images:
                images.append(url_value)
    if not images:
        og_image = first_attr(tree, ['//meta[@property="og:image"]/@content'])
        if og_image:
            images.append(absolute_url(url or BASE, og_image))
    if images:
        result["images"] = images
        result["image"] = images[0]
    return result


def parse_api_payload(payload: Any, url: str = "") -> Dict[str, Any]:
    if not isinstance(payload, dict):
        return {}
    parse = payload.get("parse")
    if not isinstance(parse, dict):
        return {}
    markup = str(parse.get("text") or "")
    if not markup.strip():
        return {}
    categories = parse.get("categories")
    if not isinstance(categories, list):
        categories = []
    title = str(parse.get("title") or _wiki_title(url)).replace("_", " ")
    result = parse_performer(markup, url, name_hint=title,
                             categories=categories)
    if result:
        result["urls"] = [canonical_url(url, title)] if title else [
            canonical_url(url)]
    return result


def fetch_performer(url: str) -> Dict[str, Any]:
    title = _wiki_title(url)
    if not title:
        return {}
    try:
        payload = get_json(api_url(url, title), site="pornopedia")
    except WebError:
        return {}
    return parse_api_payload(payload, url)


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

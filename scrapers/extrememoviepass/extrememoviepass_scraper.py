#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scrape scene and performer metadata from the ExtremeMoviePass network.

The network sells the same scenes on dozens of brand tours and on the
``extrememoviepass.com``, ``realporn.xxx`` and ``vidzflix.com`` umbrella sites.
Every site is a Next.js application: scene pages expose a ``content`` object in
``__NEXT_DATA__``, model pages expose a ``model`` object, and a public search
API powers scene and model lookups. Scene media is a signed HLS playlist
returned by the scene tokenize endpoint; the yt-dlp plugin in this package
uses it.

Both ``sceneByFragment`` and ``sceneByQueryFragment`` are implemented because
Stash's ``scrapeSingleScene`` only calls the latter, while the scene edit
button calls the former. A miss returns ``{}`` (not ``null``) so Stash never
panics on an empty script result.

Proxy handling follows the rest of the repository: ``EXTREMEMOVIEPASS_PROXY``
first when needed, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case) through ``xscrape_common.web``.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import unicodedata
import urllib.parse
from pathlib import Path, PureWindowsPath
from typing import Any, Dict, List, Optional, Sequence

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = Path(__file__).resolve().parents[1] / "_xscrape_shared"
if str(_XSCRAPE_SHARED) not in sys.path:
    sys.path.insert(0, str(_XSCRAPE_SHARED))

from xscrape_common.index import run_index_cli
from xscrape_common.stash import normalise_stash_result
from xscrape_common.tags import normalise_tag_list
from xscrape_common.titles import pick_best
from xscrape_common.web import WebError, get_json, get_text

STASH_ACTIONS = (
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
)
SEARCH_ACTIONS = ("sceneByName", "performerByName")

API_HOST = "extrememoviepass.com"
API_BASE = f"https://{API_HOST}"
SEARCH_URL = f"{API_BASE}/api/site/search"
SITE_KEY = "extrememoviepass"
TIMEOUT = 30

PAGE_PROPS_RE = re.compile(
    r"<script[^>]*\bid=[\"']__NEXT_DATA__[\"'][^>]*>(.*?)</script>",
    re.S | re.I,
)
OLD_SCENE_RE = re.compile(r"/t\d+/scenes/(.+?)_vids\.html", re.I)
SCENE_PATH_RE = re.compile(
    r"^https?://(?:www\.)?(?P<host>[^/]+)/videos/(?P<slug>[^/?#]+)", re.I)
PERFORMER_PATH_RE = re.compile(
    r"^https?://(?:www\.)?(?P<host>[^/]+)/models/(?P<slug>[^/?#]+)", re.I)
EXTENSION_RE = re.compile(r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
RESOLUTION_RE = re.compile(
    r"(?i)\b(?:2160p?|1440p?|1080p?|720p?|480p?|360p?|240p?|4k|uhd)\b")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_.|:]+|[\s\-–—_.|:]+$")
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")

BRANDS = {'allthoseboobs.com': 'All Those Boobs',
 'allthosegirlfriends.com': 'All Those Girlfriends',
 'allthosegirls.com': 'All Those Girls',
 'allthosemoms.com': 'All Those Moms',
 'amateur18.tv': 'Amateur 18',
 'analfrench.com': 'AnalFrench',
 'asianhotbunnies.com': 'Asian Hot Bunnies',
 'bangmyboobies.com': 'Bang My Boobies',
 'bigbreast.tv': 'Big Breast TV',
 'bigmacky.com': 'Big Macky',
 'bizarix.com': 'Bizarix',
 'bosslesson.com': 'Boss Lesson',
 'boundmybitch.com': 'Bound My Bitch',
 'brasilextreme.com': 'Brasil Extreme',
 'brazilianerotic.com': 'Brazilian Erotic',
 'brazilpartyorgy.com': 'Brazil Party Orgy',
 'bukkakeorgy.com': 'Bukkake Orgy',
 'candidcrush.com': 'Candid Crush',
 'castingbunnies.com': 'Casting Bunnies',
 'chubbyworlds.com': 'Chubby Worlds',
 'crazybeauties.com': 'Crazy Beauties',
 'crazyfetishpass.com': 'Crazy Fetish Pass',
 'crazymonstercock.com': 'Crazy Monster Cock',
 'crazymouthmeat.com': 'Crazy Mouth Meat',
 'crazyoldmoms.com': 'Crazy Old Moms',
 'crazypeegirls.com': 'Crazy Pee Girls',
 'crazypregnant.com': 'Crazy Pregnant',
 'crazyspandexgirls.com': 'Crazy Spandex Girls',
 'cumrotic.com': 'CumRotic',
 'czechsuperstars.com': 'Czech Superstars',
 'deep-throat.tv': 'Deep Throat',
 'dildopenetrations.com': 'Dildo Penetrations',
 'dirtyclinic.com': 'Dirty Clinic',
 'dirtyprivate.com': 'DirtyPrivate',
 'dporgasm.com': 'Dp Orgasm',
 'exgfsexxx.com': 'Ex Gf Sexxx',
 'extremetranny.com': 'Extreme Tranny',
 'fetishtransformation.com': 'Fetish Transformation',
 'firstanalteens.com': 'FirstAnalTeens',
 'fistingfiles.com': 'Fisting Files',
 'flexiangels.com': 'Flexi Angels',
 'flexidolls.com': 'Flexi Dolls',
 'flexifetishgirls.com': 'Flexi Fetish Girls',
 'flexigirls.com': 'Flexi Girls',
 'frenchpickups.com': 'FrenchPickups',
 'fuckonstreet.com': 'FuckOnStreet',
 'fuckthosechicks.com': 'Fuck Those Chicks',
 'fuckthosemoms.com': 'Fuck Those Moms',
 'germanpickups.com': 'German Pickups',
 'germanstreets.com': 'German Streets',
 'glamourinfetish.com': 'Glamour in Fetish',
 'goldwinpass.com': 'GoldwinPass',
 'grandpalove.com': 'GrandpaLove',
 'grannyguide.com': 'Granny Guide',
 'herfirstkisses.com': 'Her First Kisses',
 'hotpartysex.com': 'Hot Party Sex',
 'hotrubberbabes.com': 'Hot Rubber Babes',
 'ilikefetish.com': 'I Like Fetish',
 'ilikehandjobs.com': 'I Like Handjobs',
 'indianrealporn.com': 'Indian Real Porn',
 'juicynudists.com': 'Juicy Nudist',
 'kellyinspandex.com': 'KellyinSpandex',
 'latinlesbea.com': 'Latin Lesbea',
 'latinwildparties.com': 'Latin Wild Parties',
 'lederhosengangbang.com': 'Lederhose Gangbang',
 'lookiamhairy.com': 'Look I am Hairy',
 'lynnhd.com': 'Lynn HD',
 'maturepickup.com': 'Mature Pickup',
 'milfpower.com': 'Milf Power',
 'mountainfuckfest.com': 'Mountain Fuck Fest',
 'mybangvan.com': 'MyBangVan',
 'mybitchkate.com': 'MyBitchKate',
 'naughtybi.com': 'Naughty Bi',
 'nylonworlds.com': 'Nylon Worlds',
 'onlybreast.com': 'Only Breast',
 'onlytaboo.com': 'Only Taboo',
 'pervertclips.com': 'Pervert Clips',
 'pornonstage.com': 'Porn On Stage',
 'povmovies.com': 'POV Movies',
 'preggolovers.com': 'Preggo Lovers',
 'publiccrush.com': 'Public Crush',
 'purekisses.com': 'Pure Kisses',
 'purepee.com': 'Pure Pee',
 'purolatinas.com': 'Puro Latinas',
 'realgangbangs.com': 'Real Gang Bang',
 'realitytaboo.com': 'Reality Taboo',
 'realteendolls.com': 'Real Teen Dolls',
 'rioanal.com': 'Rio Anal',
 'riobang.com': 'Rio Bang',
 'safarisex.com': 'Safari Sex',
 'sapphiclovers.com': 'Sapphic Lovers',
 'scandalonstage.com': 'Scandal On Stage',
 'scandiporn.com': 'Scandi Porn',
 'schoolgirllust.com': 'School Girl Lust',
 'sexfair.xxx': 'Sex Fair',
 'sexflexvideo.com': 'Sex Flex Video',
 'sexycuckold.com': 'Sexy Cuckold',
 'shinykitty.com': 'ShinyKitty',
 'slipperymassage.com': 'Slippery Massage',
 'smoke-city.com': 'Smoke City',
 'spandexporn.com': 'Spandex Porn',
 'sweetpartychicks.com': 'Sweet Party Chicks',
 'thiswife.com': 'This Wife',
 'virtualxporn.com': 'Virtual X Porn',
 'voyeurpapy.com': 'Voyeur Papy',
 'whoresinpublic.com': 'WhoresInPublic',
 'wildgangbangs.com': 'Wild Gangbangs',
 'wildgroupsex.com': 'Wild Group SEX',
 'youngbondageteens.com': 'Young Bondage Teens'}

# Catch-all passes that sell the whole catalogue and are no brand of their own
UMBRELLA_SITES = {'vidzflix.com', 'realporn.xxx', 'extrememoviepass.com'}

# Brands that only redirect to the hub or run another CMS: their scenes and
# models are linked on the host they were scraped from instead
NO_SITE_OF_THEIR_OWN = {'analfrench.com',
 'dirtyprivate.com',
 'fetishtransformation.com',
 'frenchpickups.com',
 'germanpickups.com',
 'germanstreets.com',
 'indianrealporn.com',
 'kellyinspandex.com',
 'lynnhd.com',
 'mybitchkate.com',
 'pornonstage.com',
 'scandalonstage.com',
 'scandiporn.com',
 'sexfair.xxx',
 'shinykitty.com'}

# What the file name of a scene starts with for brands that share scenes
FILE_PREFIXES = {'atb': 'allthoseboobs.com',
 'atg': 'allthosegirls.com',
 'atgf': 'allthosegirlfriends.com',
 'atm': 'allthosemoms.com',
 'be': 'brazilianerotic.com',
 'biz': 'bizarix.com',
 'bl': 'bosslesson.com',
 'bm': 'bigmacky.com',
 'bmb': 'bangmyboobies.com',
 'bpo': 'brazilpartyorgy.com',
 'buo': 'bukkakeorgy.com',
 'cmc': 'crazymonstercock.com',
 'cmm': 'crazymouthmeat.com',
 'cpg': 'crazypeegirls.com',
 'cr': 'cumrotic.com',
 'csg': 'crazyspandexgirls.com',
 'cum': 'cumrotic.com',
 'dc': 'dirtyclinic.com',
 'dt': 'deep-throat.tv',
 'exgfs': 'exgfsexxx.com',
 'fat': 'firstanalteens.com',
 'fd': 'flexidolls.com',
 'ffg': 'flexifetishgirls.com',
 'fg': 'flexigirls.com',
 'fos': 'fuckonstreet.com',
 'ft': 'fetishtransformation.com',
 'ftc': 'fuckthosechicks.com',
 'ftm': 'fuckthosemoms.com',
 'gg': 'grannyguide.com',
 'gif': 'glamourinfetish.com',
 'gp': 'germanpickups.com',
 'gpl': 'grandpalove.com',
 'gwp': 'goldwinpass.com',
 'hrb': 'hotrubberbabes.com',
 'kellyinspandex': 'kellyinspandex.com',
 'mbv': 'mybangvan.com',
 'nw': 'nylonworlds.com',
 'ob': 'onlybreast.com',
 'ot': 'onlytaboo.com',
 'pk': 'purekisses.com',
 'pls': 'preggolovers.com',
 'povm': 'povmovies.com',
 'pvc': 'pervertclips.com',
 'rgb': 'realgangbangs.com',
 'rp': 'onlytaboo.com',
 'rta': 'realitytaboo.com',
 'rtd': 'realteendolls.com',
 'sc': 'sexycuckold.com',
 'sf': 'sexfair.xxx',
 'sfv': 'sexflexvideo.com',
 'sl': 'sapphiclovers.com',
 'sm': 'slipperymassage.com',
 'sos': 'scandalonstage.com',
 'sp': 'scandiporn.com',
 'spp': 'spandexporn.com',
 'vxp': 'virtualxporn.com',
 'wgs': 'wildgroupsex.com',
 'wip': 'whoresinpublic.com'}

ALL_HOSTS = set(BRANDS) | set(UMBRELLA_SITES)


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def clean_url(url: Any) -> str:
    """Remove query/fragment noise and the www prefix from a URL."""
    text = re.sub(r"\?.*", "", str(url or "").strip())
    text = re.sub(r"//www\.", "//", text, flags=re.I)
    return text.rstrip("/") if text and text.count("/") > 3 else text


def clean_text(value: Any) -> str:
    return " ".join(str(value or "").split())


def strip_markup(value: Any) -> str:
    text = html.unescape(str(value or ""))
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"</(?:p|div|li|h[1-6])>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unicodedata.normalize("NFKD", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def to_seconds(value: Any) -> Optional[int]:
    if value in (None, ""):
        return None
    parts = str(value).strip().split(":")
    if len(parts) > 3 or not all(
            re.fullmatch(r"\d+(?:\.\d+)?", part) for part in parts):
        return None
    total = round(sum(float(part) * 60 ** i
                      for i, part in enumerate(reversed(parts))))
    return total or None


def iso_date(value: Any) -> Optional[str]:
    match = re.match(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}-{int(month):02d}-{int(day):02d}"


def parse_page_props(markup: str) -> Optional[Dict[str, Any]]:
    match = PAGE_PROPS_RE.search(str(markup or ""))
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
    except (TypeError, ValueError):
        return None
    props = data.get("props") if isinstance(data, dict) else None
    page_props = props.get("pageProps") if isinstance(props, dict) else None
    return page_props if isinstance(page_props, dict) else None


def fetch_props(url: str) -> Optional[Dict[str, Any]]:
    return parse_page_props(get_text(url, site=SITE_KEY, timeout=TIMEOUT))


def search_api(keyword: str, *, kind: Optional[str] = None,
               limit: int = 20, page: int = 1) -> List[Dict[str, Any]]:
    params: Dict[str, Any] = {
        "keyword": keyword,
        "per_page": str(max(int(limit), 1)),
        "page": str(max(int(page), 1)),
    }
    if kind:
        params["type"] = kind
    url = SEARCH_URL + "?" + urllib.parse.urlencode(params)
    data = get_json(
        url, site=SITE_KEY, timeout=TIMEOUT,
        referer=f"{API_BASE}/", headers={"Accept": "application/json"})
    items = data.get("data") if isinstance(data, dict) else None
    return [item for item in items or [] if isinstance(item, dict)]


# ---------------------------------------------------------------------------
# Scene mapping
# ---------------------------------------------------------------------------


def scene_brand(raw_scene: Dict[str, Any], host: str) -> Optional[str]:
    """The brand a scene belongs to, or None when the page gives no way to tell."""
    # Every scene is sold on several sites and ``site_domain`` is just a random
    # one of them, so only the tour it is viewed on, a lone candidate or the
    # file name kept as its description identifies it definitively.
    if host not in UMBRELLA_SITES:
        return host
    brands = set(raw_scene.get("site_domains") or []) - UMBRELLA_SITES
    if len(brands) == 1:
        brand = brands.pop()
        return brand if brand in BRANDS else None
    # Some prefixes are reused for unrelated series, which the brand does not sell
    if (
        prefix := re.match(r"[a-z]+", (raw_scene.get("description") or "").lower())
    ) and (brand := FILE_PREFIXES.get(prefix[0])) in brands:
        return brand
    return None


def site_for_brand(brand: Optional[str], host: str) -> str:
    if not brand or brand in NO_SITE_OF_THEIR_OWN:
        return host
    return brand


def make_performer_url(slug: str, site: str, page_url: str) -> str:
    if site in NO_SITE_OF_THEIR_OWN:
        site = urllib.parse.urlparse(page_url).netloc
    return f"https://{site}/models/{slug}"


def scene_code(raw_scene: Dict[str, Any]) -> Optional[str]:
    scene_code_value = raw_scene.get("scene_code")
    if scene_code_value and (
            match := re.match(r"^([^_]*\d[^_]*)", str(scene_code_value))):
        return match.group(1)
    trailer = str(raw_scene.get("trailer_url") or "")
    if trailer:
        filename = urllib.parse.urlparse(trailer).path.rsplit("/", 1)[-1]
        if match := re.match(r"^(\w{2,3}\d{4})", filename):
            return match.group(1)
    if raw_scene.get("id") not in (None, ""):
        return str(raw_scene["id"])
    return None


def cover_image(raw_scene: Dict[str, Any]) -> Optional[str]:
    candidates: List[Any] = [
        raw_scene.get("trailer"),
        raw_scene.get("poster_url"),
        raw_scene.get("trailer_screencap"),
    ]
    extra = raw_scene.get("extra_thumbnails")
    if isinstance(extra, list) and extra:
        candidates.append(extra[0])
    candidates.append(raw_scene.get("thumb"))
    special = raw_scene.get("special_thumbnails")
    if isinstance(special, list) and special:
        candidates.append(special[0])
    for candidate in candidates:
        if not isinstance(candidate, str) or not candidate.strip():
            continue
        value = candidate.strip()
        if value.startswith("//"):
            value = "https:" + value
        path = urllib.parse.urlparse(value).path.lower()
        if path.endswith(IMAGE_EXTENSIONS) or "poster" in value.lower():
            return value
    return None


def _tags_from_raw(raw_tags: Any) -> List[Dict[str, str]]:
    if isinstance(raw_tags, str):
        raw_tags = raw_tags.split(",")
    tags: List[Dict[str, str]] = []
    for value in raw_tags or []:
        name = clean_text(value)
        if not name or name.casefold().startswith("css - "):
            continue
        tags.append({"name": name})
    return normalise_tag_list(tags)


def to_scraped_scene(raw_scene: Dict[str, Any], page_url: str, host: str,
                     brand: Optional[str]) -> Dict[str, Any]:
    site = site_for_brand(brand, host)
    scene: Dict[str, Any] = {}

    title = clean_text(raw_scene.get("title"))
    if title:
        scene["title"] = title
    if date := iso_date(raw_scene.get("publish_date")):
        scene["date"] = date
    if details := strip_markup(raw_scene.get("description")):
        scene["details"] = details
    if code := scene_code(raw_scene):
        scene["code"] = code
    duration = (to_seconds(raw_scene.get("seconds_duration"))
                or to_seconds(raw_scene.get("videos_duration")))
    if duration:
        scene["duration"] = str(duration)

    performers: List[Dict[str, Any]] = []
    models = raw_scene.get("models_thumbs") or raw_scene.get("models_slugs") or []
    for model in models:
        if not isinstance(model, dict):
            continue
        name = clean_text(model.get("name"))
        if not name:
            continue
        performer: Dict[str, Any] = {"name": name}
        if thumb := model.get("thumb"):
            thumb = str(thumb)
            if thumb.startswith("//"):
                thumb = "https:" + thumb
            performer["images"] = [thumb]
        if slug := model.get("slug"):
            performer["urls"] = [make_performer_url(
                str(slug), str(raw_scene.get("site_domain") or site), page_url)]
        performers.append(performer)
    if not performers and raw_scene.get("models"):
        slugs = {
            str(item.get("name")): item.get("slug")
            for item in raw_scene.get("models_slugs") or []
            if isinstance(item, dict)
        }
        for raw_name in raw_scene.get("models") or []:
            name = clean_text(raw_name)
            if not name:
                continue
            performer = {"name": name}
            if slug := slugs.get(name):
                performer["urls"] = [make_performer_url(
                    str(slug), str(raw_scene.get("site_domain") or site),
                    page_url)]
            performers.append(performer)
    # Resolve performer URLs onto the brand/site the user is viewing.
    for performer in performers:
        if performer.get("urls"):
            slug = performer["urls"][0].rsplit("/", 1)[-1]
            performer["urls"] = [f"https://{site}/models/{slug}"]
    if performers:
        scene["performers"] = performers

    if tags := _tags_from_raw(raw_scene.get("tags")):
        scene["tags"] = tags

    if brand and brand in BRANDS:
        scene["studio"] = {
            "name": BRANDS[brand],
            "urls": [f"https://{site}"],
        }
    elif host in BRANDS:
        scene["studio"] = {
            "name": BRANDS[host],
            "urls": [f"https://{host}"],
        }

    if image := cover_image(raw_scene):
        scene["image"] = image

    return scene


def find_by_old_id(old_id: str) -> Optional[str]:
    """Current URL of a scene from the retired tour, identified by old file name."""
    keywords = {re.sub(sep, " ", old_id)
                for sep in (r"[\s.-]+", r"[\s._-]+")}
    slugs = set()
    for keyword in keywords:
        for item in search_api(keyword, limit=50):
            if _squash(item.get("description") or "") == _squash(old_id):
                if slug := item.get("slug"):
                    slugs.add(str(slug))
    if len(slugs) != 1:
        return None
    return f"{API_BASE}/videos/{slugs.pop()}"


def scene_from_url(url: Any) -> Optional[Dict[str, Any]]:
    input_url = clean_url(url)
    if not input_url:
        return None
    if old := OLD_SCENE_RE.search(input_url):
        found = find_by_old_id(old.group(1))
        if not found:
            return None
        input_url = found
    try:
        parsed = urllib.parse.urlparse(input_url)
    except ValueError:
        return None
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in ALL_HOSTS:
        return None
    props = fetch_props(input_url)
    content = props.get("content") if props else None
    if not isinstance(content, dict):
        return None
    brand = scene_brand(content, host)
    scene = to_scraped_scene(content, input_url, host, brand)
    scene["urls"] = [input_url]
    return scene


def clean_query(value: Any) -> str:
    text = EXTENSION_RE.sub("", str(value or ""))
    text = text.replace("_", " ").replace(".", " ")
    text = RESOLUTION_RE.sub(" ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def scene_search(query: Any, limit: int = 20) -> List[Dict[str, Any]]:
    cleaned = clean_query(query)
    if not cleaned:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for item in search_api(cleaned, limit=max(limit * 2, 20)):
        slug = item.get("slug")
        if not slug or slug in seen:
            continue
        seen.add(slug)
        result: Dict[str, Any] = {
            "title": clean_text(item.get("title")),
            "urls": [f"{API_BASE}/videos/{slug}"],
        }
        if date := iso_date(item.get("publish_date")):
            result["date"] = date
        if image := cover_image(item):
            result["image"] = image
        brand = scene_brand(item, API_HOST)
        if brand and brand in BRANDS:
            site = site_for_brand(brand, API_HOST)
            result["studio"] = {
                "name": BRANDS[brand],
                "urls": [f"https://{site}"],
            }
        results.append(result)
        if len(results) >= limit:
            break
    return results


def scene_for_title(title: Any) -> Optional[Dict[str, Any]]:
    cleaned = clean_query(title)
    if not cleaned:
        return None
    results = scene_search(cleaned, limit=20)
    if not results:
        return None
    best = pick_best(results, cleaned)
    if not best:
        return None
    url = (best.get("urls") or [""])[0]
    if url:
        try:
            scene = scene_from_url(url)
        except WebError:
            scene = None
        if scene:
            return scene
    return best


def scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    candidates: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str):
            candidates.append(value)
        elif isinstance(value, list):
            candidates.extend(str(item) for item in value if item)
    for candidate in candidates:
        if OLD_SCENE_RE.search(candidate) or SCENE_PATH_RE.match(candidate):
            try:
                scene = scene_from_url(candidate)
            except WebError:
                scene = None
            if scene:
                return scene

    # A downloader filename keeps the retired tour's identifier, sometimes
    # followed by a resolution or format suffix.
    names: List[Any] = [payload.get("code")]
    files = payload.get("files")
    if isinstance(files, list):
        for entry in files:
            if isinstance(entry, dict) and entry.get("path"):
                names.append(PureWindowsPath(str(entry["path"])).stem)
    for raw_name in filter(None, names):
        name = str(raw_name).strip()
        for _ in range(4):
            if not name:
                break
            if found := find_by_old_id(name):
                try:
                    scene = scene_from_url(found)
                except WebError:
                    scene = None
                if scene:
                    return scene
            if not re.search(r"[\s_.-]", name):
                break
            stripped = re.sub(r"[\s_.-]+[^\s_.-]*$", "", name)
            if stripped == name:
                break
            name = stripped

    title = payload.get("title")
    if not title:
        stems = [
            PureWindowsPath(str(entry["path"])).stem
            for entry in (files or [])
            if isinstance(entry, dict) and entry.get("path")
        ]
        title = stems[0] if stems else ""
    if title:
        scene = scene_for_title(title)
        if scene:
            return scene
    return {}


# ---------------------------------------------------------------------------
# Performer mapping
# ---------------------------------------------------------------------------


def _parse_height(value: Any) -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if match := re.match(r"(\d+)\s*cm\b", text, re.I):
        return match.group(1)
    if match := re.match(r"(\d+)['\u2019]?\s*(\d+)?", text):
        feet = int(match.group(1))
        inches = int(match.group(2) or 0)
        if inches or text.endswith(("'", "\u2019")):
            return str(round((feet * 12 + inches) * 2.54))
    if match := re.match(r"^\d+(?:\.\d+)?$", text):
        number = float(text)
        return str(round(number * 100)) if number < 3 else str(round(number))
    return None


def _parse_weight(value: Any) -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if match := re.match(r"(\d+(?:\.\d+)?)\s*lbs?\b", text, re.I):
        return str(round(float(match.group(1)) / 2.2046))
    if match := re.match(r"(\d+(?:\.\d+)?)\s*kg\b", text, re.I):
        return str(round(float(match.group(1))))
    if match := re.match(r"^\d+(?:\.\d+)?$", text):
        return str(round(float(text)))
    return None


def to_scraped_performer(raw_performer: Dict[str, Any],
                         page_url: str) -> Optional[Dict[str, Any]]:
    raw = {str(key).lower(): value for key, value in raw_performer.items()}
    name = clean_text(raw.get("name"))
    if not name:
        return None
    performer: Dict[str, Any] = {"name": name}

    if gender := clean_text(raw.get("gender")):
        performer["gender"] = gender
    thumb = raw.get("thumb") or raw.get("thumbnail")
    if not thumb and isinstance(raw.get("thumbnails"), list) and raw["thumbnails"]:
        thumb = raw["thumbnails"][0]
    if thumb:
        image = str(thumb)
        if image.startswith("//"):
            image = "https:" + image
        performer["images"] = [image]
    if details := strip_markup(raw.get("bio") or raw.get("details")):
        performer["details"] = details
    if birthdate := iso_date(raw.get("birthdate")):
        if birthdate != "1969-12-31":
            performer["birthdate"] = birthdate
    if measurements := clean_text(raw.get("measurements")):
        performer["measurements"] = measurements.replace("|", "-")
    if eye_color := clean_text(raw.get("eyes") or raw.get("eye_color")):
        performer["eye_color"] = eye_color
    if ethnicity := clean_text(raw.get("ethnicity") or raw.get("race")):
        performer["ethnicity"] = ethnicity
    if height := _parse_height(raw.get("height")):
        performer["height"] = height
    if weight := _parse_weight(raw.get("weight")):
        performer["weight"] = weight
    if hair_color := clean_text(
            raw.get("haircolor") or raw.get("hair") or raw.get("hair_color")):
        performer["hair_color"] = hair_color
    if country := clean_text(raw.get("country") or raw.get("born")):
        performer["country"] = country

    tags = _tags_from_raw(raw.get("tags"))
    for key in ("orientation", "body", "pubic"):
        if value := clean_text(raw.get(key)):
            if key == "pubic" and "pube" not in value.casefold():
                value = value + " Pubes"
            tags.append({"name": value})
    if tags:
        performer["tags"] = normalise_tag_list(tags)
    return performer


def performer_from_url(url: Any) -> Optional[Dict[str, Any]]:
    input_url = clean_url(url)
    if not input_url:
        return None
    try:
        parsed = urllib.parse.urlparse(input_url)
    except ValueError:
        return None
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in ALL_HOSTS:
        return None
    props = fetch_props(input_url)
    raw = props.get("model") if props else None
    if not isinstance(raw, dict):
        return None
    performer = to_scraped_performer(raw, input_url)
    if not performer:
        return None
    performer["urls"] = [input_url]
    return performer


def performer_search(name: Any, limit: int = 20) -> List[Dict[str, Any]]:
    query = clean_text(name)
    if not query:
        return []
    results: List[Dict[str, Any]] = []
    seen = set()
    for raw in search_api(query, kind="model", limit=max(limit * 2, 20)):
        item_name = clean_text(raw.get("name"))
        slug = raw.get("slug")
        if not item_name or not slug or slug in seen:
            continue
        seen.add(slug)
        result: Dict[str, Any] = {
            "name": item_name,
            "urls": [f"{API_BASE}/models/{slug}"],
        }
        thumb = raw.get("thumb")
        if thumb:
            image = str(thumb)
            if image.startswith("//"):
                image = "https:" + image
            result["images"] = [image]
        if gender := clean_text(raw.get("gender")):
            result["gender"] = gender
        results.append(result)
        if len(results) >= limit:
            break
    return results


def performer_for_name(name: Any) -> Optional[Dict[str, Any]]:
    cleaned = clean_text(name)
    if not cleaned:
        return None
    results = performer_search(cleaned, limit=20)
    if not results:
        return None
    best = pick_best(results, cleaned, keys=("name",))
    if not best:
        return None
    url = (best.get("urls") or [""])[0]
    if url:
        try:
            performer = performer_from_url(url)
        except WebError:
            performer = None
        if performer:
            return performer
    return best


def performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    candidates: List[str] = []
    for key in ("url", "urls"):
        value = payload.get(key)
        if isinstance(value, str):
            candidates.append(value)
        elif isinstance(value, list):
            candidates.extend(str(item) for item in value if item)
    for candidate in candidates:
        if PERFORMER_PATH_RE.match(candidate):
            try:
                performer = performer_from_url(candidate)
            except WebError:
                performer = None
            if performer:
                return performer
    name = payload.get("name") or payload.get("title")
    if name:
        performer = performer_for_name(name)
        if performer:
            return performer
    return {}


# ---------------------------------------------------------------------------
# Stash action dispatch and CLI
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_from_url(payload.get("url")) or {}
    if action == "sceneByName":
        return scene_search(payload.get("name") or payload.get("title") or "")
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return scene_from_fragment(payload) or {}
    if action == "performerByURL":
        return performer_from_url(payload.get("url")) or {}
    if action == "performerByName":
        return performer_search(payload.get("name") or "")
    if action == "performerByFragment":
        return performer_from_fragment(payload) or {}
    raise ValueError(f"Unsupported Stash action: {action}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape ExtremeMoviePass network metadata.")
    parser.add_argument(
        "--stash", choices=STASH_ACTIONS,
        help="Run as a Stash script scraper: read JSON on stdin, write on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Fetch one scene by URL or old URL")
    scene.add_argument("target")

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)

    performer = sub.add_parser("performer", help="Fetch one performer by URL")
    performer.add_argument("target")

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    return parser


def _stash_result(value: Any) -> Any:
    """Recursively normalise the JSON fragment sent to Stash."""
    return normalise_stash_result(value)


def _emit(value: Any) -> int:
    print(json.dumps(_stash_result(value), ensure_ascii=False))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result

    parser = build_parser()
    args = parser.parse_args(arguments)
    try:
        if args.stash:
            try:
                payload = json.load(sys.stdin)
            except json.JSONDecodeError as error:
                print(f"error: invalid Stash input JSON: {error}",
                      file=sys.stderr)
                return 1
            if not isinstance(payload, dict):
                print("error: Stash input must be a JSON object", file=sys.stderr)
                return 1
            is_search = args.stash in SEARCH_ACTIONS
            try:
                result = stash_action(args.stash, payload)
            except Exception as error:  # keep Stash batches alive on failures
                print(f"error: operation {args.stash} failed: {error}",
                      file=sys.stderr)
                result = [] if is_search else {}
            if result is None:
                result = [] if is_search else {}
            return _emit(result)

        if args.command == "scene":
            scene = scene_from_url(args.target) or {}
            if not scene:
                print("No scene found.", file=sys.stderr)
                return 1
            return _emit(scene)
        if args.command == "search":
            return _emit(scene_search(args.title, limit=args.limit))
        if args.command == "performer":
            performer = performer_from_url(args.target) or {}
            if not performer:
                print("No performer found.", file=sys.stderr)
                return 1
            return _emit(performer)
        if args.command == "performers":
            return _emit(performer_search(args.name, limit=args.limit))

        parser.print_help()
        return 2
    except WebError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

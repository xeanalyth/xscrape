#!/usr/bin/env python3
"""Scrape Kink scene fragments from kink.com.

The YAML scraper handles URL and name scraping.  Stash's fragment actions need
to cope with several kinds of input, though:

* a full scene URL (from a "Scrape by name" result);
* a scene id (``code`` or a numeric filename);
* a title or downloader filename with the shoot id in it;
* a title with no id, in which case the site search is used.

The community Kink scraper only had ``sceneByFragment`` (a URL built from a
numeric filename), so Stash's fragment scrape failed with "scraper operation
not supported".  This script implements both fragment actions and falls back
from an id to the search page when necessary.

Proxy handling follows the rest of this repository: ``KINK_PROXY`` first, then
the standard ``HTTPS_PROXY`` / ``HTTP_PROXY`` / ``ALL_PROXY`` variables (upper
or lower case).  SOCKS proxies are routed through ``curl``.  The Kink site
sits behind Cloudflare and an age gate, so the age cookie is always sent and
``curl_cffi`` is used as an optional TLS-impersonation fallback.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

BASE = "https://www.kink.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "application/json;q=0.8,*/*;q=0.7"
)
PROXY_ENV_VARS = (
    "KINK_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
SHOOT_PATH_RE = re.compile(r"/shoot/(\d{1,6})(?:[/?#]|$)", re.I)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_NOISE_RE = re.compile(
    r"(?i)\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
    r"(?:kink(?:men|trans)?(?:\s*[.\-]?\s*com)?)"
    r"\s*[\)\]\}]*\s*")
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:/]+|[\s\-\u2013\u2014_|:/]+$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
LD_VIDEO_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I)
CARD_START_RE = re.compile(
    r'<div[^>]+data-testid=["\']'
    r'components-presentedthumbnailmacros-element-shoot-thumbnail',
    re.I)
SEARCH_TITLE_RE = re.compile(
    r'<a\b[^>]*data-testid=["\']'
    r'components-presentedthumbnailmacros-link-6["\'][^>]*>',
    re.S | re.I)

try:  # pragma: no cover - depends on the host environment
    from curl_cffi import requests as _curl_cffi_requests
except Exception:  # pragma: no cover
    _curl_cffi_requests = None

TAG_MAP = {'69': '69 Position',
 'acrylic-plug': 'Acrylic Plug',
 'air-tight': 'Airtight',
 'amateur': 'Amateur',
 'anal': 'Anal',
 'anal-fingering': 'Anal Fingering',
 'anal-fisting': 'Anal Fisting',
 'anal-gape': 'Anal Gape',
 'anal-stretching': 'Anal Stretching',
 'asian': 'Asian',
 'ass-hook': 'Ass Hook',
 'ass-to-mouth': 'Ass To Mouth',
 'athletic': 'Athletic',
 'ball-gag': 'Ball Gag',
 'bareback': 'Bareback',
 'bbc': 'BBC',
 'bbw': 'BBW',
 'bdsm': 'BDSM',
 'belly-punching': 'Belly Punching',
 'big-ass': 'Big Ass',
 'big-dick': 'Big Dick',
 'big-natural-tits': 'Big Natural Tits',
 'big-tits': 'Big Tits',
 'big-toy': 'Big Toys',
 'bisexual': 'Bisexual',
 'bizarre': 'Bizarre',
 'black': 'Black',
 'black-hair': 'Black Hair',
 'blindfold': 'Blindfold',
 'blond': 'Blond',
 'blonde': 'Blonde',
 'blowbang': 'Blowbang',
 'blowjob': 'Blowjob',
 'bondage': 'Bondage',
 'boot': 'Boot',
 'boot-worship': 'Boot Worship',
 'breast-abuse': 'Breast Abuse',
 'breast-bondage': 'Breast Bondage',
 'breeder': 'Breeder',
 'brunet': 'Brunet',
 'brunette': 'Brunette',
 'bush': 'Bush',
 'cage': 'Cage',
 'caning': 'Caning',
 'cattle-prod': 'Cattle Prod',
 'cbt': 'CBT',
 'chains': 'Chains',
 'champion': 'Champion',
 'chastity-play': 'Chastity Play',
 'choking': 'Choking',
 'circumcised': 'Circumcised',
 'clothespins': 'Clothespins',
 'clover-clamps': 'Clover Clamps',
 'cnc': 'CNC',
 'cock-worship': 'Cock Worship',
 'collar': 'Collar',
 'compilation': 'Compilation',
 'cop': 'Cop',
 'corporal-punishment': 'Corporal Punishment',
 'corset': 'Corset',
 'cosplay': 'Cosplay',
 'couple': 'Couple',
 'creampie': 'Creampie',
 'crop': 'Crop',
 'crotch-rope': 'Crotch Rope',
 'crying': 'Crying',
 'cuckolding': 'Cuckolding',
 'curvy': 'Curvy',
 'deprivation': 'Deprivation',
 'destruction': 'Destruction',
 'dildo': 'Dildo',
 'discipline': 'Discipline',
 'docking': 'Docking',
 'doctor': 'Doctor',
 'domination': 'Domination',
 'dominatrix': 'Dominatrix',
 'double-anal': 'Double Anal',
 'double-penetration': 'Double Penetration',
 'double-vaginal': 'Double Vaginal',
 'dragon-dildo': 'Dragon Dildo',
 'dunking': 'Dunking',
 'electric-dildo': 'Electric Dildo',
 'electrical-play': 'Electrical Play',
 'electro-plug': 'Electro Plug',
 'electrode-punishments': 'Electrode Punishments',
 'ems-pads': 'EMS Pads',
 'enema': 'Enema',
 'extreme': 'Extreme',
 'extreme-torment': 'Extreme Torment',
 'face-sitting': 'Face Sitting',
 'facefucking': 'Facefucking',
 'facial': 'Facial',
 'family-roleplay': 'Family Roleplay',
 'farts': 'Farts',
 'fear-play': 'Fear Play',
 'feet': 'Feet',
 'female-slave': 'Female Slave',
 'femdom': 'Femdom',
 'fetish': 'Fetish',
 'fingering': 'Fingering',
 'first-anal': 'First Anal',
 'first-boy-girl': 'First Boy/Girl',
 'first-dp': 'First DP',
 'first-fisting': 'First Fisting',
 'first-gangbang': 'First Gangbang',
 'first-porn-shoot': 'First Porn Shoot',
 'fisting': 'Fisting',
 'flogging': 'Flogging',
 'foot-torment': 'Foot Torment',
 'foot-worship': 'Foot Worship',
 'forceps-clamps': 'Forceps Clamps',
 'foreskin': 'Foreskin',
 'gag': 'Gag',
 'gangbang': 'Gangbang',
 'gaping': 'Gaping',
 'gay': 'Gay',
 'group': 'Group',
 'hair-pulling': 'Hair Pulling',
 'hairy': 'Hairy',
 'hand-gagging': 'Hand Gagging',
 'hand-job': 'Hand Job',
 'handler': 'Handler',
 'head-shaving': 'Head Shaving',
 'heels': 'High Heels',
 'hitachi': 'Hitachi',
 'hot-wax': 'Hot Wax',
 'humiliation': 'Humiliation',
 'interracial': 'Interracial',
 'jockstrap': 'Jockstrap',
 'kinky': 'Kinky',
 'latex': 'Latex',
 'latin': 'Latin',
 'latina': 'Latina',
 'latinx': 'Latinx',
 'leather': 'Leather',
 'leather-belt': 'Leather Belt',
 'leather-cuffs': 'Leather Cuffs',
 'leather-gloves': 'Leather Gloves',
 'lesbian': 'Lesbian',
 'lift-and-carry': 'Lift And Carry',
 'lingerie': 'Lingerie',
 'male-sub': 'Male Sub',
 'mask': 'Mask',
 'massage': 'Massage',
 'medical-fetish': 'Medical Fetish',
 'metal-bondage': 'Metal Bondage',
 'metal-plug': 'Metal Plug',
 'milf': 'MILF',
 'mixed': 'Mixed',
 'mouth-spreader': 'Mouth Spreader',
 'muscle': 'Muscle',
 'muscle-worship': 'Muscle Worship',
 'muscular': 'Muscular',
 'natural-boobs': 'Natural Boobs',
 'nipple-clamps': 'Nipple Clamps',
 'nipple-torment': 'Nipple Torment',
 'noose': 'Noose',
 'nurse': 'Nurse',
 'nylons-stockings': 'Nylons & Stockings',
 'older-and-younger': 'Older/Younger',
 'oral-sex': 'Oral Sex',
 'orgasm-denial': 'Orgasm Denial',
 'orgy': 'Orgy',
 'outdoors': 'Outdoors',
 'paddle': 'Paddle',
 'pain': 'Pain',
 'pain-slut': 'Pain Slut',
 'parody': 'Parody',
 'pegging': 'Pegging',
 'pet-play': 'Pet Play',
 'petite': 'Petite',
 'pierced-nipples': 'Pierced Nipples',
 'pierced-pussy': 'Pierced Pussy',
 'piss-play': 'Piss Play',
 'pony-play': 'Pony Play',
 'pov': 'POV',
 'predicament-bondage': 'Predicament Bondage',
 'prolapse': 'Prolapse',
 'prostate-stimulation': 'Prostate Stimulation',
 'public': 'Public',
 'punching': 'Punching',
 'puppy-play': 'Puppy Play',
 'pussy-eating': 'Pussy Eating',
 'redhead': 'Redhead',
 'reverse-gangbang': 'Reverse Gangbang',
 'rimming': 'Rimming',
 'role-play': 'Role Play',
 'rope-bondage': 'Rope Bondage',
 'rough-sex': 'Rough Sex',
 'sadism': 'Sadism',
 'savage-cuckolding': 'Savage Cuckolding',
 'scissoring': 'Scissoring',
 'shackle': 'Shackle',
 'shrimping': 'Shrimping',
 'single-tail': 'Single Tail',
 'sissification': 'Sissification',
 'slapping': 'Slapping',
 'slave': 'Slave',
 'slim': 'Slim',
 'small-tits': 'Small Tits',
 'smothering': 'Smothering',
 'sniffing': 'Sniffing',
 'sounding': 'Sounding',
 'spanking': 'Spanking',
 'speculum': 'Speculum',
 'spit-roast': 'Spit Roast',
 'sploshing': 'Sploshing',
 'squirting': 'Squirting',
 'stocks': 'Stocks',
 'straight-jacket': 'Straight Jacket',
 'straight-stud': 'Straight Stud',
 'strap-on': 'Strap On',
 'stud': 'Stud',
 'sub': 'Sub',
 'submission': 'Submission',
 'suspension': 'Suspension',
 'swallow': 'Swallow',
 'swingers': 'Swingers',
 'sybian': 'Sybian',
 'tag-team': 'Tag Team',
 'taser': 'Taser',
 'tattoo': 'Tattoo',
 'teacher': 'Teacher',
 'teen-18-plus': 'Teen (18+)',
 'tens-unit': 'Tens Unit',
 'threesome': 'Threesome',
 'tickling': 'Tickling',
 'titty-fucking': 'Titty Fucking',
 'top': 'Top',
 'ts': 'TS',
 'twink': 'Twink',
 'uncircumcised': 'Uncircumcised',
 'uniform': 'Uniform',
 'vaginal-fisting': 'Vaginal Fisting',
 'vaginal-penetration': 'Vaginal Penetration',
 'vibrator': 'Vibrator',
 'violet-wand': 'Violet Wand',
 'voyeur': 'Voyeur',
 'water-boarding': 'Water Boarding',
 'water-tank': 'Water Tank',
 'weights': 'Weights',
 'whipping': 'Whipping',
 'wrestling': 'Wrestling',
 'zapper': 'Zapper',
 'zipper': 'Zipper'}


class ScraperError(RuntimeError):
    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None


def _normalize_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _headers(referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": HTML_ACCEPT,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
        "Cookie": "age_gate_accepted=1",
    }


def _curl_text(url: str, proxy: str) -> str:
    if not shutil.which("curl"):
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset KINK_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY")
    cmd = [
        "curl", "-sSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy, "-A", USER_AGENT,
        "-H", f"Accept: {HTML_ACCEPT}",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {BASE}/",
        "-H", "Cookie: age_gate_accepted=1",
        "-w", "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset KINK_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(url, headers=_headers())
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set KINK_PROXY or HTTPS_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


def _curl_cffi_text(url: str) -> str:
    if _curl_cffi_requests is None:
        raise ScraperError(
            "Kink requested a browser/TLS challenge and curl_cffi is not "
            "installed. Install it with 'python3 -m pip install curl_cffi'.")
    try:
        response = _curl_cffi_requests.get(
            url,
            impersonate="chrome",
            timeout=TIMEOUT,
            headers=_headers(),
            proxy=_proxy(),
        )
    except Exception as exc:  # curl_cffi raises its own request exceptions
        raise ScraperError(f"Request failed for {url}: {exc}") from exc
    if response.status_code >= 400:
        raise ScraperError(
            f"HTTP {response.status_code} for {url}",
            status=response.status_code)
    return response.text


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_text(url: str, proxy: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy)
        if proxy.casefold().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables")
        return _urllib_text(url, proxy)
    try:
        return _urllib_text(url, None)
    except ScraperError as exc:
        if exc.status in (403, 429, 503):
            return _curl_cffi_text(url)
        raise


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    return " ".join(text.split())


def _match(pattern: str, text: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _json_ld_video(markup: str) -> Dict[str, Any]:
    for match in LD_VIDEO_RE.finditer(markup):
        try:
            data = json.loads(match.group(1))
        except (TypeError, ValueError):
            continue
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("@type") == "VideoObject":
                return item
    return {}


def _parse_duration(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    if text.isdigit():
        return int(text)
    match = re.search(r"(?<!\d)(\d{1,2}:\d{2}(?::\d{2})?)(?!\d)", text)
    if match:
        parts = [int(part) for part in match.group(1).split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    iso = re.fullmatch(
        r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", text, re.I)
    if iso:
        days, hours, minutes, seconds = (
            int(part or 0) for part in iso.groups())
        return ((days * 24 + hours) * 60 + minutes) * 60 + seconds
    return None


def _tag_name(slug: str) -> str:
    slug = re.sub(r"-(bdsm|kinkmen|kinktrans|trans)$", "", slug)
    if slug in TAG_MAP:
        return TAG_MAP[slug]
    return " ".join(part.capitalize() for part in slug.split("-") if part)


def _unique(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for value in values:
        key = value.casefold()
        if value and key not in seen:
            seen.add(key)
            result.append(value)
    return result


def parse_scene(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    if not markup or "<html" not in markup.casefold():
        raise ScraperError("Kink scene page is empty or not HTML")

    ld = _json_ld_video(markup)
    title = _clean_text(ld.get("name"))
    if not title:
        title = _clean_text(_match(
            r'<div[^>]+id=["\']shootPage["\'].*?<h1[^>]*>(.*?)</h1>',
            markup))
    if not title:
        raise ScraperError("Kink scene has no title")

    code = _match(r'data-shootid=["\'](\d+)["\']', markup)
    canonical = _match(
        r'(<link[^>]+rel=["\']canonical["\'][^>]*>)', markup)
    page_url = _attr(canonical, "href") if canonical else url
    if not page_url and code:
        page_url = f"{BASE}/shoot/{code}"

    # Keep everything from the shoot container to the end of the page. The
    # tag list sits after nested <section> elements, so stopping at the first
    # section would drop all tags.
    shoot_block = _match(
        r'(<div[^>]+id=["\']shootPage["\'].*)', markup) or markup
    studio_name = _attr(shoot_block, "data-channelname")
    channel_href = _match(
        r'(<a\b[^>]*data-testid=["\']'
        r'shoots-maindata-link-channel-name["\'][^>]*>)', shoot_block)
    channel_url = _attr(channel_href, "href") if channel_href else None

    performers: List[Dict[str, str]] = []
    for tag in re.finditer(
            r'<a\b[^>]*data-testid=["\']shoots-performers-link[^>]*>'
            r'(.*?)</a>', markup, re.S | re.I):
        attrs = tag.group(0)
        name = _clean_text(re.sub(r"<[^>]+>", " ", tag.group(1)))
        name = re.sub(r",\s*$", "", name).strip()
        href = _attr(attrs, "href")
        if not name:
            continue
        performer = {"name": name}
        if href:
            performer["url"] = urllib.parse.urljoin(BASE + "/", href)
        performers.append(performer)

    tags: List[str] = []
    for href in re.findall(
            r'<a\b[^>]*href=["\']([^"\']*/tag/[^"\']+)["\']',
            shoot_block, re.I):
        path = urllib.parse.urlsplit(html.unescape(href)).path
        slug = path.rstrip("/").rsplit("/", 1)[-1]
        slug = urllib.parse.unquote(slug)
        if slug:
            tags.append(_tag_name(slug))

    date = str(ld.get("uploadDate") or "")[:10] or None
    scene: Dict[str, Any] = {
        "title": title,
        "code": code,
        "date": date,
        "details": str(ld.get("description") or "").strip() or None,
        "image": str(ld.get("thumbnailUrl") or "").strip() or None,
        "url": page_url,
        "duration": _parse_duration(ld.get("duration")),
        "performers": performers,
        "tags": [{"name": name} for name in _unique(tags)],
    }
    if studio_name:
        scene["studio"] = {"name": studio_name}
        if channel_url:
            scene["studio"]["url"] = urllib.parse.urljoin(
                BASE + "/", channel_url)
    return {key: value for key, value in scene.items()
            if value not in (None, "", [], {})}


def parse_search_results(markup: str) -> List[Dict[str, Any]]:
    starts = [match.start() for match in CARD_START_RE.finditer(markup or "")]
    results: List[Dict[str, Any]] = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(markup)
        card = markup[start:end]
        title_tag = SEARCH_TITLE_RE.search(card)
        if not title_tag:
            continue
        tag = title_tag.group(0)
        href = _attr(tag, "href")
        title = _attr(tag, "title") or _clean_text(
            _match(r">(.*?)</a>", card))
        if not href or not title:
            continue
        results.append({
            "title": title,
            "url": urllib.parse.urljoin(BASE + "/", href),
        })
    return results


def parse_performer(markup: str, url: Optional[str] = None) -> Dict[str, Any]:
    from lxml import html as lxml_html

    if not markup or not markup.strip():
        raise ScraperError("Kink model page is empty or not HTML")
    doc = lxml_html.fromstring(markup)

    def text_of(node) -> str:
        return " ".join("".join(node.itertext()).split()) if node is not None else ""

    h1 = doc.xpath("//h1")
    name = text_of(h1[0]) if h1 else ""
    name = re.sub(r"\s+BDSM$", "", name, flags=re.I).strip()
    if not name:
        raise ScraperError("Kink model has no name")

    tags: List[str] = []
    label = doc.xpath("//span[contains(text(), 'Tags')]")
    if label:
        for node in label[0].xpath("following-sibling::a/span"):
            value = text_of(node)
            if value:
                tags.append(value)
    tags = _unique(tags)

    lower_tags = {tag.casefold(): tag for tag in tags}

    def tag_value(*names: str) -> Optional[str]:
        for name in names:
            if name.casefold() in lower_tags:
                return lower_tags[name.casefold()]
        return None

    def replace_tag(source: Optional[str], mapping: Dict[str, str]) -> Optional[str]:
        if not source:
            return None
        for pattern, value in mapping.items():
            if re.search(pattern, source, re.I):
                return value
        return None

    twitter = _first(doc, "//a[contains(@href, 'twitter.com')]/@href")
    image = _first(
        doc, "(//div[contains(@class, 'kink-slider-images')]//img/@data-src)[1]")
    gender = None
    scripts = doc.xpath("//script[contains(., 'KinkyTracking.all')]/text()")
    if scripts:
        match = re.search(
            r'.+?"((?:modelGender)|(?:genderIds))":"'
            r'((?:woman)|(?:man)|(?:nonbinary)|(?:tsman)|(?:tswoman)|(?:unknown))"',
            scripts[0], re.I)
        if match:
            gender = {
                "woman": "Female",
                "man": "Male",
                "tswoman": "Transgender Female",
                "tsman": "Transgender Male",
                "nonbinary": "Non-Binary",
                "unknown": None,
            }.get(match.group(2).casefold())

    urls: List[str] = []
    data_ids = doc.xpath("//button[@data-id]/@data-id")
    multi = None
    if scripts:
        multi_match = re.search(r"multiSite:\s*'([^']+)'", scripts[0])
        if multi_match:
            multi = multi_match.group(1)
    if data_ids and multi:
        urls.append(f"https://{multi}/model/{data_ids[0]}")
    if not urls and url:
        urls.append(url)

    details = "\n".join(doc.xpath("//span[@id='bioDescription']/text()")).strip()

    performer: Dict[str, Any] = {
        "name": name,
        "urls": urls,
        "twitter": twitter,
        "image": image,
        "details": details or None,
        "gender": gender,
        "tags": [{"name": tag} for tag in tags],
        "tattoos": "Yes" if tag_value("Tattoo") else None,
        "piercings": tag_value("Pierced"),
        "fake_tits": replace_tag(tag_value("Fake Boobs", "Natural Boobs"),
                                  {"Fake": "Yes", "Natural": "No"}),
        "hair_color": (
            re.sub(r"\sHair", "", tag_value(
                "Black Hair", "Brunette", "Blonde", "Redhead"), flags=re.I)
            if tag_value("Black Hair", "Brunette", "Blonde", "Redhead") else None
        ),
        "ethnicity": tag_value("White", "Black", "Latin", "Asian", "Mixed"),
        "circumcised": replace_tag(
            tag_value("Circumcised", "Uncircumcised"),
            {"Uncircumcised": "Uncut", "Circumcised": "Cut"}),
    }
    return {key: value for key, value in performer.items()
            if value not in (None, "", [], {})}


def _first(doc, xpath: str) -> Optional[str]:
    for value in doc.xpath(xpath):
        text = (" ".join(value.itertext()).split()
                if hasattr(value, "itertext") else str(value or "").split())
        text = " ".join(text).strip()
        if text:
            return text
    return None


def parse_performer_search(markup: str) -> List[Dict[str, Any]]:
    from lxml import html as lxml_html

    doc = lxml_html.fromstring(markup or "")
    results: List[Dict[str, Any]] = []
    seen = set()
    for anchor in doc.xpath(
            "//a[contains(@href, '/model/') and "
            "not(ancestor::div[contains(@class, 'swimlane')])]"):
        href = anchor.get("href")
        if not href:
            continue
        name = ""
        images = anchor.xpath(".//img/@alt")
        if images:
            name = images[0]
        if not name:
            name = " ".join("".join(anchor.itertext()).split())
        name = re.sub(r"\s+BDSM\b.*$", "", name, flags=re.I).strip()
        if not name:
            continue
        url = urllib.parse.urljoin(BASE + "/", href)
        key = (name.casefold(), url)
        if key in seen:
            continue
        seen.add(key)
        results.append({"name": name, "url": url})
    return results



def extract_shoot_id(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    match = SHOOT_PATH_RE.search(text)
    if match:
        return match.group(1)
    if re.fullmatch(r"\d{1,6}", text):
        return text
    match = re.search(r"\((\d{1,6})\)", text)
    if match:
        return match.group(1)
    # A leading id is safe only when it is a filename-style id followed by a
    # separator; otherwise titles such as "18 Year Old ..." would be mistaken
    # for shoot 18.
    match = re.match(r"^\s*(\d{3,6})[-_.]", text)
    if match:
        return match.group(1)
    return None


def clean_title(value: Any) -> str:
    text = str(value or "").strip()
    text = EXTENSION_RE.sub("", text)
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = EDGE_SEPARATORS_RE.sub("", text)
    return " ".join(text.split()).strip()


def normalize_title(value: str) -> str:
    return " ".join(TITLE_NOISE_RE.sub(" ", (value or "").casefold()).split())


def fetch_scene(value: Any) -> Dict[str, Any]:
    shoot_id = extract_shoot_id(value)
    if shoot_id and not str(value).strip().startswith("http"):
        value = f"{BASE}/shoot/{shoot_id}"
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Could not find a Kink shoot URL or id")
    if url.startswith("/"):
        url = urllib.parse.urljoin(BASE + "/", url)
    return parse_scene(http_text(url), url)


def fetch_performer(value: Any) -> Dict[str, Any]:
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Could not find a Kink model URL")
    if url.startswith("/"):
        url = urllib.parse.urljoin(BASE + "/", url)
    return parse_performer(http_text(url), url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    query = " ".join(str(name or "").split())
    if not query:
        return []
    url = f"{BASE}/models?" + urllib.parse.urlencode({"q": query})
    return parse_performer_search(http_text(url))[:limit]



SEARCH_STOPWORDS = {
    "the", "and", "with", "for", "from", "that", "this", "her", "his",
    "she", "him", "into", "over", "under", "when", "while", "after",
    "before", "again", "very", "much", "more", "than", "then", "they",
    "them", "their", "your", "you", "our", "out", "off", "onto", "about",
    "video", "scene", "clip", "full", "hd", "xxx", "porn", "com",
}


def _search_page(query: str) -> List[Dict[str, Any]]:
    url = f"{BASE}/shoots?{urllib.parse.urlencode({'q': query})}"
    return parse_search_results(http_text(url))


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    query = clean_title(title)
    if not query:
        return []
    scenes = _search_page(query)
    if scenes:
        return scenes[:limit] if limit else scenes

    # Long titles and performer-leading titles often return nothing from the
    # site search. Retry with progressively smaller keyword windows.
    words = [
        word for word in re.findall(r"[A-Za-z0-9]+", query)
        if len(word) >= 3 and word.lower() not in SEARCH_STOPWORDS
    ]
    attempts = 0
    for size in (3, 2, 1):
        for index in range(len(words) - size + 1):
            candidate = " ".join(words[index:index + size])
            if candidate.casefold() == query.casefold():
                continue
            attempts += 1
            if attempts > 8:
                return []
            scenes = _search_page(candidate)
            if scenes:
                return scenes[:limit] if limit else scenes
    return []


def pick_best_result(
        results: Iterable[Dict[str, Any]],
        title: str) -> Optional[Dict[str, Any]]:
    candidates = [result for result in results if isinstance(result, dict)]
    if not candidates:
        return None
    wanted = normalize_title(title)
    if not wanted:
        return candidates[0]
    for result in candidates:
        if normalize_title(str(result.get("title") or "")) == wanted:
            return result
    for result in candidates:
        candidate = normalize_title(str(result.get("title") or ""))
        if candidate.startswith(wanted) or wanted.startswith(candidate):
            return result
    return candidates[0]


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    shoot_id = extract_shoot_id(title)
    if shoot_id:
        return fetch_scene(shoot_id)
    if not cleaned:
        return None
    best = pick_best_result(search_scenes(cleaned), cleaned)
    if not best:
        return None
    return fetch_scene(best["url"])


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    urls = payload.get("urls")
    url = payload.get("url") or (
        urls[0] if isinstance(urls, list) and urls else None)
    if url and "/shoot/" in str(url):
        return fetch_scene(url)

    code = payload.get("code")
    if code and str(code).isdigit():
        return fetch_scene(str(code))

    title = payload.get("title") or payload.get("name") or ""
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}
    scene = scene_for_title(str(title))
    if not scene:
        # No match is a normal empty result, not a scraper failure.
        return {}
    return scene


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    urls = payload.get("urls")
    url = payload.get("url") or (
        urls[0] if isinstance(urls, list) and urls else None)
    if url and "/model/" in str(url):
        return fetch_performer(url)
    name = str(payload.get("name") or "").strip()
    if name:
        results = search_performers(name, limit=1)
        if results:
            return fetch_performer(results[0]["url"])
    return {}


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))
    if action == "sceneByName":
        return search_scenes(
            str(payload.get("name") or payload.get("title") or ""), limit=20)
    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))
    if action == "performerByName":
        return search_performers(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    results = search_scenes(args.title, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Scrape kink.com metadata.")
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL", "performerByName",
                 "performerByFragment"],
        help="Run as a Stash script scraper: read JSON on stdin, write on stdout")
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Fetch one scene")
    scene.add_argument("target", help="Shoot URL or id")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search by title")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the site's shoots listing."""
    if kind not in {"scene", "auto", "all"}:
        return []
    scenes = parse_search_results(http_text(f"{BASE}/shoots?q="))
    return [{"url": scene["url"], "title": scene["title"]} for scene in scenes[:limit or None]]


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
    if _index_result is not None:
        return _index_result
    global _proxy_override
    parser = build_parser()
    args = parser.parse_args(argv)
    _proxy_override = args.proxy

    try:
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            search_action = args.stash.endswith("ByName")
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:  # keep Stash batches alive on scraper failures
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            if result is None:
                result = [] if search_action else {}
            print(json.dumps(_stash_result(result), ensure_ascii=False))
            return 0

        if not getattr(args, "func", None):
            parser.print_help()
            return 2
        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        return 0


def _stash_result(value):
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


if __name__ == "__main__":
    sys.exit(main())

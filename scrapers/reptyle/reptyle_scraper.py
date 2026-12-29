#!/usr/bin/env python3
"""Scrape scene, performer and series metadata from the Reptyle network.

The TeamSkeet/Reptyle/Gamma tour sites (teamskeet.com, familystrokes.com,
mylf.com, freeuse.com, swappz.com, badmilfs.com, ...) are server-rendered
Astro sites with a shared template. They are metadata-only tour scrapers: the
full scenes are members-only and only the free public trailer is available.

* ``/movies/<slug>`` movie pages carry schema.org ``VideoObject`` JSON-LD
  (title, description, thumbnail, upload date, performers, tags) plus the
  series/substudio link and a Cloudflare Stream embed id.
* ``/models/<slug>`` profile pages carry ``ProfilePage``/``Person`` JSON-LD
  and a row of physical facts (hair, ethnicity, nationality, measurements).
* ``/search?filter=<query>`` returns video cards, including hidden cards that
  the "Load More" button reveals.
* ``/series`` lists every TeamSkeet substudio/series with its poster and scene
  count, and ``/series/<slug>`` collection pages carry ``CollectionPage``
  JSON-LD.
* ``/series/premium`` lists the studio sites under the wider TeamSkeet /
  Reptyle umbrella (TeamSkeet, FamilyStrokes, MYLF, Swappz, FreeUse, Pervz).

The sites redirect traffic outside their allowed regions to a ``/verify``
funnel, so proxy support follows the environment Stash runs in:
``REPTYLE_PROXY`` or ``TEAMSKEET_PROXY`` (or ``--proxy``) overrides, then the
standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``group``, ``series``, ``studios``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or an array of fragments) to stdout.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))),
    "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.images import get_image_data_url as _get_image_data_url
from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.teamskeet.com"
SITE_DOMAINS = (
    "analmom.com", "app.reptyle.com", "badmilfs.com", "bbcparadise.com",
    "bffs.com", "blackvalleygirls.com", "dadcrush.com", "daughterswap.com",
    "dyked.com", "exxxtrasmall.com", "familystrokes.com", "fostertapes.com",
    "freakyfembots.com", "freeuse.com", "freeusefantasy.com",
    "freeusemilf.com", "gingerpatch.com", "hijabhookup.com",
    "hijabmylfs.com", "innocenthigh.com", "latinateam.com", "littleasians.com",
    "lusthd.com", "momswap.com", "mormongirlz.com", "mybabysittersclub.com",
    "mylf.com", "mylfdom.com", "notmygrandpa.com", "pervdoctor.com",
    "pervmom.com", "pervnana.com", "pervprincipal.com", "pervtherapy.com",
    "pervz.com", "povlife.com", "shoplyfter.com", "shoplyftermylf.com",
    "sislovesme.com", "sisswap.com", "stayhomepov.com", "stepsiblings.com",
    "swappz.com", "teamskeet.com", "teencurves.com", "teenpies.com",
    "teensloveanal.com", "teensloveblackcocks.com", "thickumz.com",
    "tinysis.com", "usepov.com",
)
# Studios and sites under the wider TeamSkeet/Reptyle umbrella, read from the
# TeamSkeet /series/premium page. TeamSkeet is one of the six studio sites.
UMBRELLA_STUDIOS = {
    "TeamSkeet": "teamskeet.com",
    "FamilyStrokes": "familystrokes.com",
    "MYLF": "mylf.com",
    "Swappz": "swappz.com",
    "FreeUse": "freeuse.com",
    "Pervz": "pervz.com",
}
UMBRELLA_SITES = {
    "teamskeet.com": "TeamSkeet",
    "familystrokes.com": "FamilyStrokes",
    "mylf.com": "MYLF",
    "swappz.com": "Swappz",
    "freeuse.com": "FreeUse",
    "pervz.com": "Pervz",
}
# Substudios/series listed on https://www.teamskeet.com/series. The slug maps
# to the display name shown on the series page and scene cards.
TEAMSKEET_SERIES = {
    "exxxtrasmall": "Exxxtra Small",
    "bffs": "BFFS",
    "teenpies": "Teen Pies",
    "my-babysitters-club": "My BabySitters Club",
    "breeding-material": "Breeding Material",
    "hijab-hookup": "Hijab Hookup",
    "innocenthigh": "Innocent High",
    "stepsiblings": "StepSiblings",
    "shesnew": "She's New",
    "bad-milfs": "BadMilfs",
    "tomboyz": "Tomboyz",
    "teen-curves": "Teen Curves",
    "brat-tamer": "Brat Tamer",
    "teamskeet-singles": "TeamSkeet Singles",
    "my-first": "My First",
    "teens-love-anal": "Teens Love Anal",
    "oyeloca": "Oye Loca",
    "teens-love-black-cocks": "Teens Love Black Cocks",
    "titty-attack": "Titty Attack",
    "dyked": "Dyked",
    "little-asians": "Little Asians",
    "mormon-girlz": "Mormon Girlz",
    "this-girl-sucks": "This Girl Sucks",
    "my-dirty-uncle": "My Dirty Uncle",
    "all-stars": "TeamSkeet AllStars",
    "therealworkout": "The Real Workout",
    "povlife": "POV Life",
    "i-made-porn": "I Made Porn",
    "thickumz": "Thickumz",
    "black-valley-girls": "Black Valley Girls",
    "gingerpatch": "GingerPatch",
    "bracefaced": "Brace Faced",
    "stay-home-pov": "StayHomePOV",
    "she-seduced-me": "She Seduced Me",
    "after-dark": "After Dark",
    "messy-jessy": "Messy Jessy",
    "the-loft": "The Loft",
    "daddy-pounds": "Daddy Pounds",
    "our-little-secret": "Our Little Secret",
    "glowupz": "Glowupz",
    "passport-bros": "Passport Bros",
    "ciao-bella": "Ciao Bella",
    "under-the-table": "Under the Table",
    "hussie-pass": "Hussie Pass",
}
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "REPTYLE_PROXY",
    "TEAMSKEET_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(r"/movies/(?P<slug>[^/?#]+)", re.I)
MODEL_PATH_RE = re.compile(r"/models/(?P<slug>[^/?#]+)", re.I)
SERIES_PATH_RE = re.compile(r"/series/(?P<slug>[^/?#]+)", re.I)
SITEMAP_MODEL_RE = re.compile(
    r"<loc>\s*https?://(?:www\.)?[^/<\s]+/models/([^/<\s]+)\s*</loc>",
    re.I,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:team\s*skeet|team\s*skeet\s*com|"
    r"family\s*strokes|familystrokes|mylf|freeuse|swappz|bad\s*milfs|"
    r"daughterswap|dad\s*crush)\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
    r"\s*[\)\]\}]*\s*",
    re.I,
)
STUDIO_MAP = {
    "BFFS": "BFFs",
    "BadMilfs": "Bad MILFs",
    "DadCrush": "Dad Crush",
    "Extras": "TeamSkeet Extras",
    "GingerPatch": "Ginger Patch",
    "Hussie Pass": "Hussie Pass",
    "StayHomePOV": "Stay Home POV",
    "StepSiblings": "Step Siblings",
    "TeenJoi": "Teen JOI",
    "TeamSkeet X BritStudioxxx": "TeamSkeet X BritStudio.XXX",
    "TeamSkeet X EvilAngel": "TeamSkeet X Evil Angel",
    "TeamSkeet X Joy Bear": "TeamSkeet X JoyBear",
    "TeamSkeet X Molly RedWolf": "TeamSkeet X MollyRedWolf",
    "TeamSkeet X OZ Fellatio Queens": "TeamSkeet X Aussie Fellatio Queens",
    "TeamSkeet X SpankMonster": "TeamSkeet X Spank Monster",
    "Family Strokes": "Family Strokes: The Series",
    "Not My Grandpa": "Not My Grandpa!",
    "FreeUse Milf": "Freeuse MILF",
    "FreeUse Singles": "Freeuse Singles",
    "UsePOV": "Use POV",
    "AnalMom": "Anal Mom",
    "BBCParadise": "BBC Paradise",
    "FullOfJoi": "Full Of JOI",
    "GotMylf": "Got MYLF",
    "LoneMilf": "Lone MILF",
    "MYLF Of The Month": "MYLF of the Month",
    "MilfBody": "MILF Body",
    "MomDrips": "Mom Drips",
    "MomShoot": "Mom Shoot",
    "MylfBlows": "MYLF Blows",
    "MylfBoss": "MYLF Boss",
    "MylfSelects": "MYLF Selects",
    "StayHomeMilf": "Stay Home MILF",
}
SERIES_NAME_BY_CASE = {
    name.casefold(): name for name in TEAMSKEET_SERIES.values()
}


def canonical_series_name(name: Any, slug: Optional[str] = None) -> str:
    """Return the canonical TeamSkeet substudio name for a series card."""
    key = str(slug or "").strip().casefold()
    if key and key in TEAMSKEET_SERIES:
        return TEAMSKEET_SERIES[key]
    text = _clean_text(name)
    if not text:
        return ""
    if text.casefold() in SERIES_NAME_BY_CASE:
        return SERIES_NAME_BY_CASE[text.casefold()]
    return STUDIO_MAP.get(text, text)


DEFAULT_TAGS = {
    "TeamSkeet Classics": ["Re-release"],
    "TeamSkeet Selects": ["Compilation"],
    "Mylf Classics": ["Re-release"],
    "Mylf Selects": ["Compilation"],
    "SayUncle Classics": ["Re-release"],
}
TAGS_MAP = {
    "Pumps": "Woman's Heels",
    "Boy / Girl": "Twosome (Straight)",
    "Girl / Girl": "Twosome (Lesbian)",
    "Boy / Boy": "Twosome (Gay)",
    "Boy / Girl / Girl": "Threesome (BGG)",
    "Boy / Boy / Girl": "Threesome (BBG)",
    "Girl / Girl / Girl": "Threesome (Lesbian)",
    "Boy / Boy / Boy": "Threesome (Gay)",
    "Boy / Girl / Boy / Girl": "Foursome (BBGG)",
    "Boy / Girl / Girl / Girl": "Foursome (BGGG)",
    "Girl / Boy / Boy / Boy": "Foursome (BBBG)",
    "2 Girl Bj": "Double Blowjob (2 Mouths)",
    "Veiny": "Veiny Dick",
}
JSON_LD_RE = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.S | re.I,
)
ANCHOR_RE = re.compile(r'<a\b([^>]*)>(.*?)</a>', re.S | re.I)
FACT_BLOCK_RE = re.compile(
    r'<div\b[^>]*class=["\'][^"\']*\bmh-fact\b[^"\']*["\'][^>]*>(.*?)</div>',
    re.S | re.I,
)
ISO_DURATION_RE = re.compile(
    r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?$")

FACT_KEYS = {
    "hair": "hair_color",
    "hair color": "hair_color",
    "eye color": "eye_color",
    "eyes": "eye_color",
    "ethnicity": "ethnicity",
    "nationality": "country",
    "country": "country",
    "measurements": "measurements",
    "height": "height",
    "weight": "weight",
    "birthday": "birthdate",
    "birthdate": "birthdate",
    "date of birth": "birthdate",
}

COUNTRY_MAP = {
    "american": "US", "usa": "US", "united states": "US",
    "united states of america": "US",
    "canadian": "CA", "canada": "CA",
    "british": "GB", "english": "GB", "scottish": "GB", "welsh": "GB",
    "united kingdom": "GB", "england": "GB", "scotland": "GB", "wales": "GB",
    "irish": "IE", "ireland": "IE",
    "australian": "AU", "australia": "AU",
    "new zealander": "NZ", "new zealand": "NZ",
    "french": "FR", "france": "FR",
    "german": "DE", "germany": "DE",
    "italian": "IT", "italy": "IT",
    "spanish": "ES", "spain": "ES",
    "brazilian": "BR", "brazil": "BR",
    "japanese": "JP", "japan": "JP",
    "korean": "KR", "south korean": "KR", "south korea": "KR",
    "chinese": "CN", "china": "CN",
    "russian": "RU", "russia": "RU",
    "ukrainian": "UA", "ukraine": "UA",
    "czech": "CZ", "czechia": "CZ", "czech republic": "CZ",
    "hungarian": "HU", "hungary": "HU",
    "polish": "PL", "poland": "PL",
    "romanian": "RO", "romania": "RO",
    "mexican": "MX", "mexico": "MX",
    "colombian": "CO", "colombia": "CO",
    "argentinian": "AR", "argentine": "AR", "argentina": "AR",
    "venezuelan": "VE", "venezuela": "VE",
    "dutch": "NL", "netherlands": "NL",
    "belgian": "BE", "belgium": "BE",
    "swedish": "SE", "sweden": "SE",
    "norwegian": "NO", "norway": "NO",
    "danish": "DK", "denmark": "DK",
    "finnish": "FI", "finland": "FI",
    "swiss": "CH", "switzerland": "CH",
    "austrian": "AT", "austria": "AT",
    "portuguese": "PT", "portugal": "PT",
    "greek": "GR", "greece": "GR",
    "turkish": "TR", "turkey": "TR",
    "indian": "IN", "india": "IN",
    "filipino": "PH", "philippines": "PH",
    "thai": "TH", "thailand": "TH",
    "vietnamese": "VN", "vietnam": "VN",
    "south african": "ZA", "south africa": "ZA",
    "nigerian": "NG", "nigeria": "NG",
    "kenyan": "KE", "kenya": "KE",
    "lebanese": "LB", "lebanon": "LB",
    "israeli": "IL", "israel": "IL",
    "egyptian": "EG", "egypt": "EG",
    "moroccan": "MA", "morocco": "MA",
    "iranian": "IR", "iran": "IR",
    "iraqi": "IQ", "iraq": "IQ",
    "syrian": "SY", "syria": "SY",
    "jordanian": "JO", "jordan": "JO",
    "saudi": "SA", "saudi arabian": "SA", "saudi arabia": "SA",
    "emirati": "AE", "united arab emirates": "AE",
    "pakistani": "PK", "pakistan": "PK",
    "bangladeshi": "BD", "bangladesh": "BD",
    "sri lankan": "LK", "sri lanka": "LK",
    "nepali": "NP", "nepal": "NP",
    "indonesian": "ID", "indonesia": "ID",
    "malaysian": "MY", "malaysia": "MY",
    "singaporean": "SG", "singapore": "SG",
    "hong kong": "HK",
    "taiwanese": "TW", "taiwan": "TW",
    "croatian": "HR", "croatia": "HR",
    "serbian": "RS", "serbia": "RS",
    "slovak": "SK", "slovakia": "SK",
    "slovenian": "SI", "slovenia": "SI",
    "bulgarian": "BG", "bulgaria": "BG",
    "estonian": "EE", "estonia": "EE",
    "latvian": "LV", "latvia": "LV",
    "lithuanian": "LT", "lithuania": "LT",
    "belarusian": "BY", "belarus": "BY",
    "chilean": "CL", "chile": "CL",
    "peruvian": "PE", "peru": "PE",
    "ecuadorian": "EC", "ecuador": "EC",
    "uruguayan": "UY", "uruguay": "UY",
    "paraguayan": "PY", "paraguay": "PY",
    "cuban": "CU", "cuba": "CU",
    "dominican": "DO", "dominican republic": "DO",
    "puerto rican": "PR", "puerto rico": "PR",
}

_MONTHS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3,
    "mar": 3, "april": 4, "apr": 4, "may": 5, "june": 6, "jun": 6,
    "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9,
    "sep": 9, "sept": 9, "october": 10, "oct": 10, "november": 11,
    "nov": 11, "december": 12, "dec": 12,
}

_sitemap_model_caches: Dict[str, List[str]] = {}
_proxy_override: Optional[str] = None


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------------------
# HTTP helpers (proxy aware)
# ---------------------------------------------------------------------------


def _normalize_proxy(value: Any) -> str:
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override is not None:
        value = str(_proxy_override).strip()
        return _normalize_proxy(value) if value else None
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _headers(referer: Optional[str] = None) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml,"
                  "application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
    }


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _is_verify_url(url: str) -> bool:
    path = urllib.parse.urlsplit(str(url or "")).path.casefold()
    return path == "/verify" or path.startswith("/verify/")


def _verify_error(url: str) -> ScraperError:
    return ScraperError(
        "Reptyle/TeamSkeet redirected %s to its region/age verification "
        "funnel; configure REPTYLE_PROXY, TEAMSKEET_PROXY or HTTPS_PROXY "
        "for the site" % url,
        status=403,
    )


def _curl_text(url: str, proxy: str, referer: Optional[str] = None) -> str:
    marker = "__XSCRAPE_META__"
    cmd = [
        "curl", "-sS", "-L", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/xhtml+xml,application/xml,"
              "application/json;q=0.9,*/*;q=0.8",
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {referer or BASE + '/'}",
        "-w", f"\n{marker} %{{http_code}} %{{url_effective}}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset REPTYLE_PROXY/TEAMSKEET_PROXY/HTTPS_PROXY/HTTP_PROXY/"
            "ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    body = proc.stdout.decode("utf-8", "replace")
    status = 0
    final_url = url
    if f"\n{marker} " in body:
        body, meta = body.rsplit(f"\n{marker} ", 1)
        parts = meta.strip().split(" ", 1)
        try:
            status = int(parts[0])
        except (TypeError, ValueError):
            status = 0
        if len(parts) > 1:
            final_url = parts[1].strip() or url
    if _is_verify_url(final_url):
        raise _verify_error(url)
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str],
                 referer: Optional[str] = None) -> str:
    request = urllib.request.Request(url, headers=_headers(referer))
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            final_url = response.geturl()
            if _is_verify_url(final_url):
                raise _verify_error(url)
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(
            f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set REPTYLE_PROXY, "
            "TEAMSKEET_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked."
        ) from exc
    return body.decode(charset, "replace")


def http_text(url: str, proxy: Optional[str] = None,
              referer: Optional[str] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy, referer)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset "
                "the proxy environment variables")
        return _urllib_text(url, proxy, referer)
    return _urllib_text(url, None, referer)


def _fetch_bytes(url: str, headers: Optional[Dict[str, str]] = None,
                 timeout: int = TIMEOUT) -> Tuple[bytes, str]:
    proxy = _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    request_headers = _headers()
    if headers:
        request_headers.update(headers)
    if proxy and shutil.which("curl"):
        cmd = [
            "curl", "-sS", "-L", "--compressed", "--max-time", str(timeout),
            "--proxy", proxy, "-A", request_headers.get("User-Agent", USER_AGENT),
        ]
        for key, value in request_headers.items():
            if key.casefold() == "user-agent":
                continue
            cmd.extend(["-H", f"{key}: {value}"])
        cmd.append(url)
        proc = subprocess.run(cmd, capture_output=True)
        if proc.returncode != 0:
            raise ScraperError(f"Image request failed for {url}")
        return proc.stdout, ""
    request = urllib.request.Request(url, headers=request_headers)
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    with open_request(request, timeout=timeout) as response:
        return response.read(), response.headers.get_content_type() or ""


def _image_client(url: str, headers: Optional[Dict[str, str]] = None,
                  timeout: float = TIMEOUT) -> Tuple[bytes, str]:
    return _fetch_bytes(url, headers=headers, timeout=int(timeout))


def _image_data_url(url: Any, page_url: str,
                    cache: Optional[Dict[str, Optional[str]]] = None
                    ) -> Optional[str]:
    return _get_image_data_url(
        url, client=_image_client, timeout=TIMEOUT,
        referer=page_url, cache=cache)


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = re.sub(r"(?i)<\s*/?\s*(?:br|p)\s*/?\s*>", "\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _match(markup: str, pattern: str, flags: int = re.S) -> Optional[str]:
    match = re.search(pattern, markup, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _absolute(value: Any, base: str = BASE + "/") -> Optional[str]:
    text = html.unescape(str(value or "")).strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def _json_ld_items(markup: str) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for match in JSON_LD_RE.finditer(markup):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        graph = data.get("@graph") if isinstance(data, dict) else None
        candidates = graph if isinstance(graph, list) else (
            data if isinstance(data, list) else [data])
        items.extend(item for item in candidates if isinstance(item, dict))
    return items


def _typed_item(markup: str, wanted: str) -> Dict[str, Any]:
    return next(
        (item for item in _json_ld_items(markup)
         if str(item.get("@type") or "").casefold() == wanted.casefold()),
        {},
    )


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return "-".join(match.groups())
    match = re.match(
        r"([A-Za-z]+)\s+(\d{1,2}),?\s+(\d{4})", text)
    if match:
        month = _MONTHS.get(match.group(1).casefold())
        if month:
            try:
                return _dt.date(
                    int(match.group(3)), month, int(match.group(2))
                ).isoformat()
            except ValueError:
                pass
    match = re.match(r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})", text)
    if match:
        month = _MONTHS.get(match.group(2).casefold())
        if month:
            try:
                return _dt.date(
                    int(match.group(3)), month, int(match.group(1))
                ).isoformat()
            except ValueError:
                pass
    return None


def _parse_duration(value: Any) -> Optional[int]:
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    text = _clean_text(value)
    if not text:
        return None
    match = ISO_DURATION_RE.match(text)
    if match:
        days, hours, minutes, seconds = (
            float(part) if part else 0.0 for part in match.groups())
        total = (
            days * 86400 + hours * 3600 + minutes * 60 + seconds)
        return int(total) if total > 0 else None
    if re.fullmatch(r"\d{1,2}:\d{2}(?::\d{2})?", text):
        parts = [int(part) for part in text.split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return None


def _dedupe(values: Iterable[str]) -> List[str]:
    seen = set()
    result = []
    for value in values:
        text = _clean_text(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def clean_title(value: str) -> str:
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|"
        r"4k|uhd)\b)+\s*$",
        "",
        text,
    )
    text = re.sub(
        r"(?i)\s*\|\s*[^|]*\b(?:porn\s+video|team\s*skeet)\b.*$",
        "",
        text,
    )
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def _slugify(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold().replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def scene_slug_from(value: Any) -> str:
    text = str(value or "").strip()
    match = SCENE_PATH_RE.search(text)
    if match:
        return match.group("slug")
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a TeamSkeet movie slug in {value!r}")
    return slug


def model_slug_from(value: Any) -> str:
    text = str(value or "").strip()
    match = MODEL_PATH_RE.search(text)
    if match:
        return match.group("slug")
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a TeamSkeet model slug in {value!r}")
    return slug


def series_slug_from(value: Any) -> str:
    text = str(value or "").strip()
    match = SERIES_PATH_RE.search(text)
    if match:
        return match.group("slug")
    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a TeamSkeet series slug in {value!r}")
    return slug


def is_scene_url(value: Any) -> bool:
    return bool(SCENE_PATH_RE.search(str(value or "")))


def is_performer_url(value: Any) -> bool:
    return bool(MODEL_PATH_RE.search(str(value or "")))


def is_group_url(value: Any) -> bool:
    return bool(SERIES_PATH_RE.search(str(value or "")))


def _base_for(value: Any, default: str = BASE) -> str:
    text = str(value or "").strip()
    if text.startswith(("http://", "https://")):
        parts = urllib.parse.urlsplit(text)
        if parts.netloc:
            return f"{parts.scheme}://{parts.netloc}"
    return default


def _url_on_same_host(value: Any, kind: str, slug: str,
                      default: str = BASE) -> str:
    text = str(value or "").strip()
    if text.startswith(("http://", "https://")):
        parts = urllib.parse.urlsplit(text)
        if parts.netloc:
            return urllib.parse.urlunsplit(
                (parts.scheme, parts.netloc, f"/{kind}/{slug}", "", ""))
    return f"{default}/{kind}/{slug}"


def scene_url_from(value: Any) -> str:
    return _url_on_same_host(
        value, "movies", scene_slug_from(value), BASE)


def performer_url_from(value: Any) -> str:
    return _url_on_same_host(
        value, "models", model_slug_from(value), BASE)


def series_url_from(value: Any) -> str:
    return _url_on_same_host(
        value, "series", series_slug_from(value), BASE)


def _site_display_name(url: str) -> str:
    host = (urllib.parse.urlsplit(str(url or "")).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return {
        "teamskeet.com": "TeamSkeet",
        "familystrokes.com": "Family Strokes",
        "mylf.com": "MYLF",
        "mylfdom.com": "MYLF",
        "freeuse.com": "Freeuse",
        "swappz.com": "Swappz",
        "pervz.com": "Pervz",
        "app.reptyle.com": "Reptyle",
    }.get(host, host.split(".")[0].replace("-", " ").title())


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def parse_scene(markup: str, url: str) -> Dict[str, Any]:
    if not markup or "Page Not Found" in markup[:2000]:
        raise ScraperError(f"Scene not found at {url}", status=404)
    video = _typed_item(markup, "VideoObject")
    title = _clean_text(
        video.get("name")
        or _match(markup, r'<h1\b[^>]*class=["\'][^"\']*meta-title'
                          r'[^"\']*["\'][^>]*>(.*?)</h1>')
        or _match(markup, r'<meta\b[^>]*property=["\']og:title["\'][^>]*'
                          r'content=["\']([^"\']*)["\']')
        or _match(markup, r"<title>(.*?)</title>")
    )
    if not title:
        raise ScraperError("Video has no title")

    details = _clean_text(video.get("description") or "")
    if not details:
        details = _clean_text(_match(
            markup,
            r'<div\b[^>]*class=["\'][^"\']*meta-desc[^"\']*["\'][^>]*>(.*?)</div>',
        ))
    if details and details.casefold() == title.casefold():
        details = None

    performers: List[Dict[str, Any]] = []
    seen_names = set()
    for actor in video.get("actor") or []:
        if isinstance(actor, dict):
            name = _clean_text(actor.get("name"))
            actor_url = _absolute(actor.get("url"), url)
        else:
            name = _clean_text(actor)
            actor_url = None
        if not name or name.casefold() in seen_names:
            continue
        seen_names.add(name.casefold())
        person: Dict[str, Any] = {"name": name}
        if actor_url:
            person["url"] = actor_url
        performers.append(person)

    if not performers:
        starring = _match(
            markup,
            r'<p\b[^>]*class=["\'][^"\']*starring[^"\']*["\'][^>]*>(.*?)</p>')
        for anchor in ANCHOR_RE.finditer(starring or ""):
            href = _attr(anchor.group(1), "href")
            if not href or "/models/" not in href:
                continue
            name = _clean_text(anchor.group(2))
            if not name or name.casefold() in seen_names:
                continue
            seen_names.add(name.casefold())
            person = {"name": name}
            actor_url = _absolute(href, url)
            if actor_url:
                person["url"] = actor_url
            performers.append(person)

    tags = []
    for genre in video.get("genre") or []:
        name = _clean_text(genre)
        if name and name.casefold() != "null":
            tags.append(TAGS_MAP.get(name, name))
    if not tags:
        for match in re.finditer(
                r'<li\b[^>]*class=["\'][^"\']*\btag\b[^"\']*["\'][^>]*>(.*?)</li>',
                markup, re.S | re.I):
            name = _clean_text(match.group(1))
            if name and name.casefold() != "null":
                tags.append(TAGS_MAP.get(name, name))

    studio: Optional[Dict[str, Any]] = None
    studio_name = ""
    for anchor in ANCHOR_RE.finditer(markup):
        attrs = anchor.group(1)
        classes = (_attr(attrs, "class") or "").split()
        if "series-link" not in classes:
            continue
        studio_name = _clean_text(anchor.group(2))
        href = _attr(attrs, "href")
        if studio_name:
            series_slug = None
            if href:
                slug_match = re.search(r"/series/([^/?#]+)", href, re.I)
                if slug_match:
                    series_slug = slug_match.group(1).casefold()
            studio_name = canonical_series_name(studio_name, series_slug)
            studio = {"name": studio_name}
            studio_url = _absolute(href, url)
            if studio_url:
                studio["url"] = studio_url
            break
    if studio is None:
        studio = {"name": _site_display_name(url)}
        studio_name = studio["name"]
    for extra in DEFAULT_TAGS.get(studio_name, []):
        tags.append(extra)

    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    image = video.get("thumbnailUrl")
    if isinstance(image, list):
        image = next((item for item in image if item), None)
    if isinstance(image, dict):
        image = image.get("url")
    if not image:
        image = _match(
            markup,
            r'<meta\b[^>]*property=["\']og:image["\'][^>]*'
            r'content=["\']([^"\']*)["\']',
        )

    fragment: Dict[str, Any] = {
        "title": title,
        "code": scene_slug_from(url),
        "url": _absolute(canonical, url) if canonical else scene_url_from(url),
        "date": _parse_date(video.get("uploadDate")),
        "duration": _parse_duration(video.get("duration")),
        "image": _absolute(image, url),
        "details": details,
        "studio": studio,
        "performers": performers,
        "tags": [{"name": name} for name in _dedupe(tags)],
    }
    return _without_empty(fragment)


def parse_scene_list(markup: str,
                     base_url: str = BASE + "/") -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    seen = set()
    for anchor in ANCHOR_RE.finditer(markup):
        attrs = anchor.group(1)
        classes = (_attr(attrs, "class") or "").split()
        if "vcard" not in classes:
            continue
        href = _attr(attrs, "href")
        if not href or "/movies/" not in href:
            continue
        url = _absolute(href, base_url)
        if not url or url in seen:
            continue
        body = anchor.group(2)
        title = _match(
            body,
            r'<div\b[^>]*class=["\'][^"\']*vcard-title[^"\']*["\'][^>]*>'
            r'(.*?)</div>')
        if not title:
            title = _match(body, r'<img\b[^>]*\balt=["\']([^"\']+)["\']')
        title = _clean_text(title)
        if not title:
            continue
        image = _match(body, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        if not image:
            image = _match(body, r'<img\b[^>]*\bdata-src=["\']([^"\']+)["\']')
        series = _match(
            body,
            r'<span\b[^>]*class=["\'][^"\']*vcard-series[^"\']*["\'][^>]*>'
            r'(.*?)</span>')
        series_name = canonical_series_name(series)
        names = _match(
            body,
            r'<span\b[^>]*class=["\'][^"\']*vcard-views[^"\']*["\'][^>]*>'
            r'(.*?)</span>')
        performers = [
            {"name": name} for name in _dedupe(
                part.strip() for part in re.split(r",", _clean_text(names)))
        ]
        scene: Dict[str, Any] = {
            "title": title,
            "url": url,
            "image": _absolute(image, base_url),
            "studio": {"name": series_name} if series_name else None,
            "performers": performers,
        }
        seen.add(url)
        scenes.append(_without_empty(scene))
    return scenes


def search_scenes(title: str, limit: Optional[int] = None,
                  base: str = BASE) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    query = urllib.parse.urlencode({"filter": title.strip()})
    try:
        scenes = parse_scene_list(
            http_text(f"{base}/search?{query}"), f"{base}/")
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    return scenes[:limit] if limit else scenes


def fetch_scene(value: Any) -> Dict[str, Any]:
    url = scene_url_from(value)
    fragment = parse_scene(http_text(url), url)
    if fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def scene_for_title(title: str, limit: int = 20,
                    base: str = BASE) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    scenes = search_scenes(cleaned, limit=limit, base=base)
    best = _pick_best_title(scenes, cleaned, keys=("title",))
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _country_code(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    key = text.casefold()
    if key in COUNTRY_MAP:
        return COUNTRY_MAP[key]
    if re.fullmatch(r"[A-Za-z]{2}", text):
        return text.upper()
    return None


def _height_cm(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.match(r"(\d+)\s*'\s*(\d+)?\s*\"?", text)
    if match:
        feet = int(match.group(1))
        inches = int(match.group(2) or 0)
        return str(round((feet * 12 + inches) * 2.54))
    match = re.search(r"(\d+(?:\.\d+)?)\s*cm\b", text, re.I)
    if match:
        return str(round(float(match.group(1))))
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:in|inch|inches)\b", text, re.I)
    if match:
        return str(round(float(match.group(1)) * 2.54))
    if re.fullmatch(r"\d{2,3}(?:\.\d+)?", text):
        return str(round(float(text)))
    return None


def _weight_kg(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:lbs?|pounds?)\b", text, re.I)
    if match:
        return str(round(float(match.group(1)) * 0.45359237))
    match = re.search(r"(\d+(?:\.\d+)?)\s*kg\b", text, re.I)
    if match:
        return str(round(float(match.group(1))))
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return str(round(float(text)))
    return None


def parse_performer(markup: str, url: str) -> Dict[str, Any]:
    if not markup or "Page Not Found" in markup[:2000]:
        raise ScraperError(f"Performer not found at {url}", status=404)
    profile = _typed_item(markup, "ProfilePage")
    person = profile.get("mainEntity") if isinstance(profile, dict) else None
    if not isinstance(person, dict):
        person = _typed_item(markup, "Person")
    name = _clean_text(person.get("name") if isinstance(person, dict) else None)
    if not name:
        name = _clean_text(_match(
            markup,
            r'<h1\b[^>]*class=["\'][^"\']*mh-facts-name[^"\']*["\'][^>]*>'
            r'(.*?)</h1>',
        ))
    if not name:
        raise ScraperError("Performer page has no name")

    image = person.get("image") if isinstance(person, dict) else None
    if isinstance(image, list):
        image = next((item for item in image if item), None)
    if isinstance(image, dict):
        image = image.get("url")
    if not image:
        image = _match(
            markup,
            r'<div\b[^>]*class=["\'][^"\']*mh-hero-avatar[^"\']*["\'][^>]*>'
            r'.*?<img\b[^>]*\bsrc=["\']([^"\']+)["\']',
        )

    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    details = _clean_text(
        person.get("description") if isinstance(person, dict) else "")
    if details and details.casefold() == name.casefold():
        details = None

    fragment: Dict[str, Any] = {
        "name": name,
        "url": _absolute(canonical, url) if canonical else url,
        "image": _absolute(image, url),
        "details": details,
    }

    for block in FACT_BLOCK_RE.finditer(markup):
        body = block.group(1)
        label = _clean_text(_match(
            body,
            r'<span\b[^>]*class=["\'][^"\']*mh-fact-label[^"\']*["\'][^>]*>'
            r'(.*?)</span>',
        ))
        value = _clean_text(_match(
            body,
            r'<(?:span|a)\b[^>]*class=["\'][^"\']*mh-fact-value[^"\']*'
            r'["\'][^>]*>(.*?)</(?:span|a)>',
        ))
        if not label or not value:
            continue
        key = FACT_KEYS.get(label.casefold().rstrip(":"))
        if not key or key in fragment:
            continue
        if key == "country":
            mapped = _country_code(value)
            if mapped:
                fragment[key] = mapped
        elif key == "height":
            mapped = _height_cm(value)
            if mapped:
                fragment[key] = mapped
        elif key == "weight":
            mapped = _weight_kg(value)
            if mapped:
                fragment[key] = mapped
        elif key == "birthdate":
            mapped = _parse_date(value)
            if mapped:
                fragment[key] = mapped
        else:
            fragment[key] = value

    return _without_empty(fragment)


def parse_model_list(markup: str) -> List[Dict[str, Any]]:
    models: List[Dict[str, Any]] = []
    seen = set()
    for anchor in ANCHOR_RE.finditer(markup):
        attrs = anchor.group(1)
        classes = (_attr(attrs, "class") or "").split()
        if "mcard" not in classes:
            continue
        href = _attr(attrs, "href")
        if not href or "/models/" not in href:
            continue
        url = _absolute(href)
        if not url or url in seen:
            continue
        body = anchor.group(2)
        name = _clean_text(_match(
            body,
            r'<div\b[^>]*class=["\'][^"\']*mcard-name[^"\']*["\'][^>]*>'
            r'(.*?)</div>',
        ))
        if not name:
            name = _clean_text(_match(
                body, r'<img\b[^>]*\balt=["\']([^"\']+)["\']'))
        if not name:
            continue
        image = _match(body, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        seen.add(url)
        models.append(_without_empty({
            "name": name,
            "url": url,
            "image": _absolute(image),
        }))
    return models


def _fetch_performer_profile(value: Any, embed: bool) -> Dict[str, Any]:
    url = performer_url_from(value)
    fragment = parse_performer(http_text(url), url)
    if embed and fragment.get("image"):
        embedded = _image_data_url(fragment["image"], url)
        if embedded:
            fragment["image"] = embedded
        else:
            fragment.pop("image", None)
    return fragment


def fetch_performer(value: Any) -> Dict[str, Any]:
    return _fetch_performer_profile(value, embed=True)


def _model_slugs_from_sitemap(base: str = BASE) -> List[str]:
    if base in _sitemap_model_caches:
        return _sitemap_model_caches[base]
    try:
        markup = http_text(f"{base}/sitemap.xml")
    except ScraperError:
        _sitemap_model_caches[base] = []
        return []
    _sitemap_model_caches[base] = _dedupe(SITEMAP_MODEL_RE.findall(markup))
    return _sitemap_model_caches[base]


def search_performers(name: str, limit: int = 20,
                      base: str = BASE) -> List[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return []
    wanted = _slugify(cleaned)
    if not wanted:
        return []

    results: List[Dict[str, Any]] = []
    direct_slug = model_slug_from(cleaned)
    if direct_slug:
        try:
            fragment = _fetch_performer_profile(
                f"{base}/models/{direct_slug}", embed=False)
        except ScraperError as exc:
            if exc.status not in (404, 410):
                raise
        else:
            if _slugify(str(fragment.get("name") or "")) == wanted:
                results.append(fragment)
                return results[:limit]

    candidates: List[str] = []
    compact = wanted.replace("-", "")
    for slug in _model_slugs_from_sitemap(base):
        if slug == direct_slug:
            continue
        if _slugify(slug) == wanted or slug.replace("-", "") == compact:
            candidates.append(slug)
        if len(candidates) >= 5:
            break

    for slug in candidates:
        try:
            fragment = _fetch_performer_profile(
                f"{base}/models/{slug}", embed=False)
        except ScraperError as exc:
            if exc.status in (404, 410):
                continue
            raise
        if _slugify(str(fragment.get("name") or "")) == wanted:
            results.append(fragment)
            if len(results) >= limit:
                break
    return results[:limit]


def performer_for_name(name: str, base: str = BASE) -> Optional[Dict[str, Any]]:
    results = search_performers(name, limit=1, base=base)
    return results[0] if results else None


# ---------------------------------------------------------------------------
# Series / group parsing
# ---------------------------------------------------------------------------


def parse_group(markup: str, url: str) -> Dict[str, Any]:
    if not markup or "Page Not Found" in markup[:2000]:
        raise ScraperError(f"Series not found at {url}", status=404)
    page = _typed_item(markup, "CollectionPage")
    name = _clean_text(page.get("name") if isinstance(page, dict) else None)
    if not name:
        name = _clean_text(_match(markup, r"<h1\b[^>]*>(.*?)</h1>"))
    if not name:
        raise ScraperError("Series page has no name")
    name = canonical_series_name(name, series_slug_from(url))
    synopsis = _clean_text(
        page.get("description") if isinstance(page, dict) else "")
    image = page.get("image") if isinstance(page, dict) else None
    if isinstance(image, list):
        image = next((item for item in image if item), None)
    if isinstance(image, dict):
        image = image.get("url")
    canonical = _match(
        markup,
        r'<link\b[^>]*rel=["\']canonical["\'][^>]*href=["\']([^"\']+)["\']',
    )
    fragment: Dict[str, Any] = {
        "name": name,
        "synopsis": synopsis,
        "url": _absolute(canonical, url) if canonical else series_url_from(url),
        "front_image": _absolute(image, url),
        "studio": {"name": _site_display_name(url)},
    }
    return _without_empty(fragment)


def fetch_group(value: Any) -> Dict[str, Any]:
    url = series_url_from(value)
    fragment = parse_group(http_text(url), url)
    if fragment.get("front_image"):
        embedded = _image_data_url(fragment["front_image"], url)
        if embedded:
            fragment["front_image"] = embedded
        else:
            fragment.pop("front_image", None)
    return fragment


# ---------------------------------------------------------------------------
# TeamSkeet substudios and umbrella studio sites
# ---------------------------------------------------------------------------


def parse_series_list(markup: str,
                      base_url: str = BASE + "/") -> List[Dict[str, Any]]:
    """Parse the substudio/series cards from ``/series``."""
    series: List[Dict[str, Any]] = []
    seen = set()
    scard_re = re.compile(
        r'<a\b[^>]*href=["\']/series/(?P<slug>[^"\'#?]+)["\'][^>]*'
        r'class=["\'][^"\']*\bscard\b[^"\']*["\'][^>]*>(?P<body>.*?)</a>',
        re.S | re.I,
    )
    for match in scard_re.finditer(markup):
        slug = html.unescape(match.group("slug")).strip("/").casefold()
        if not slug or slug == "premium" or slug in seen:
            continue
        body = match.group("body")
        name = _clean_text(
            _match(body, r'class=["\'][^"\']*\bscard-name\b[^"\']*["\'][^>]*>(.*?)</div>')
        )
        name = canonical_series_name(name, slug)
        if not name:
            name = _clean_text(_match(
                body, r'<img\b[^>]*\balt=["\']([^"\']+)["\']'))
        count_match = re.search(
            r'class=["\'][^"\']*\bscard-count\b[^"\']*["\'][^>]*>'
            r'(\d+)', body, re.I)
        image = _match(body, r'<img\b[^>]*\bsrc=["\']([^"\']+)["\']')
        seen.add(slug)
        entry: Dict[str, Any] = {
            "name": name,
            "slug": slug,
            "url": _absolute(f"/series/{slug}", base_url),
            "image": _absolute(image, base_url),
        }
        if count_match:
            entry["scene_count"] = int(count_match.group(1))
        series.append(_without_empty(entry))
    return series


def parse_umbrella_studios(markup: str) -> List[Dict[str, Any]]:
    """Parse the studio sites listed on the TeamSkeet /series/premium page."""
    found: Dict[str, Dict[str, Any]] = {}
    # The premium page renders the umbrella studios as poster cards and logo
    # chips with /studios/ or /networkposters/ artwork and alt text naming the
    # studio.
    for match in re.finditer(
            r'<img\b[^>]*\bsrc=["\']([^"\']*/(?:studios|networkposters)/[^"\']+)'
            r'["\'][^>]*\balt=["\']([^"\']+)["\']'
            r'|<img\b[^>]*\balt=["\']([^"\']+)["\'][^>]*\bsrc=["\']'
            r'([^"\']*/(?:studios|networkposters)/[^"\']+)["\']',
            markup, re.I):
        image = match.group(1) or match.group(4)
        alt = _clean_text(match.group(2) or match.group(3))
        if not alt:
            continue
        canonical = next(
            (studio for studio in UMBRELLA_STUDIOS
             if studio.casefold() == alt.casefold()
             or studio.casefold().replace(" ", "") == alt.casefold().replace(" ", "")),
            alt,
        )
        key = canonical.casefold()
        if key in found:
            continue
        found[key] = _without_empty({
            "name": canonical,
            "domain": UMBRELLA_STUDIOS.get(canonical) or UMBRELLA_SITES.get(
                canonical.casefold()),
            "logo": _absolute(image),
        })
    if not found:
        # Fallback to the plain text labels in the network-poster row.
        for match in re.finditer(
                r'class=["\'][^"\']*pw-item\b[^"\']*["\'][^>]*>(.*?)</div>\s*</div>',
                markup, re.S | re.I):
            text = " ".join(
                re.sub(r"<[^>]+>", " ", match.group(1)).split())
            for name in UMBRELLA_STUDIOS:
                if name.casefold() in text.casefold():
                    key = name.casefold()
                    found.setdefault(key, {
                        "name": name,
                        "domain": UMBRELLA_STUDIOS[name],
                    })
    ordered: List[Dict[str, Any]] = []
    for name in UMBRELLA_STUDIOS:
        entry = found.get(name.casefold())
        if entry:
            ordered.append(entry)
    for key, entry in found.items():
        if entry not in ordered:
            ordered.append(entry)
    return ordered

def fetch_substudios(base: str = BASE) -> List[Dict[str, Any]]:
    try:
        markup = http_text(f"{base}/series")
    except ScraperError:
        return [
            {"name": name, "slug": slug, "url": f"{base}/series/{slug}"}
            for slug, name in TEAMSKEET_SERIES.items()
        ]
    return parse_series_list(markup, f"{base}/")


def fetch_umbrella_studios(base: str = BASE) -> List[Dict[str, Any]]:
    try:
        markup = http_text(f"{base}/series/premium")
    except ScraperError:
        return [
            {"name": name, "domain": domain}
            for name, domain in UMBRELLA_STUDIOS.items()
        ]
    return parse_umbrella_studios(markup)


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    url = payload.get("url")
    base = _base_for(url)

    if action == "sceneByURL":
        return fetch_scene(url or "")

    if action == "sceneByName":
        name = clean_title(str(payload.get("name") or payload.get("title") or ""))
        return search_scenes(name, limit=20, base=base)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        if url and is_scene_url(url):
            return fetch_scene(url)
        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        return scene_for_title(str(title), base=base) or {}

    if action == "performerByURL":
        return fetch_performer(url or "")

    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""),
            limit=20, base=base)

    if action == "performerByFragment":
        if url and is_performer_url(url):
            return fetch_performer(url)
        return performer_for_name(
            str(payload.get("name") or ""), base=base) or {}

    if action == "groupByURL":
        return fetch_group(url or "")

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_scene(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scenes(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = _pick_best_title(results, query, keys=("title",))
    print(json.dumps([
        {**scene, "best_match": scene is best} for scene in results
    ], indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_performer(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    results = search_performers(args.name, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_group(args: argparse.Namespace) -> int:
    print(json.dumps(fetch_group(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_series(args: argparse.Namespace) -> int:
    results = fetch_substudios()
    if not results:
        print("No series found.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_studios(args: argparse.Namespace) -> int:
    results = fetch_umbrella_studios()
    if not results:
        print("No umbrella studios found.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scrape Reptyle/TeamSkeet network metadata "
            "(Stash-compatible fragments)."
        ))
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL",
                 "performerByName", "performerByFragment", "groupByURL"],
        help="Run as a Stash script scraper",
    )
    sub = parser.add_subparsers(dest="command")
    scene = sub.add_parser("scene")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)
    search = sub.add_parser("search")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)
    performer = sub.add_parser("performer")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)
    performers = sub.add_parser("performers")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)
    group = sub.add_parser("group")
    group.add_argument("target")
    group.set_defaults(func=_cmd_group)
    series = sub.add_parser("series")
    series.set_defaults(func=_cmd_series)
    studios = sub.add_parser("studios")
    studios.set_defaults(func=_cmd_studios)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603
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
            except Exception as exc:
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

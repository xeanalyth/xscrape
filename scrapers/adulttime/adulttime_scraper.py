#!/usr/bin/env python3
"""Scrape scene, gallery, group and performer metadata from the Adult Time network.

The Adult Time network sites (adulttime.com, puretaboo.com, girlsway.com,
devilsfilm.com, joymii.com, 21sextury.com, burningangel.com and many more)
share the Gamma/Algolia freetour catalogue. Each site embeds the same
short-lived Algolia search key in ``window.env``:

    window.env = {"api":{"algolia":{"applicationID":"...","apiKey":"..."}}}

The ``all_scenes`` index carries scene metadata, ``all_photosets`` galleries,
``all_movies`` groups and ``all_actors_latest_desc`` performer profiles.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or an array of fragments) to stdout.

No third-party Python packages are required. Proxy support follows the
environment Stash runs in: ``ADULTTIME_PROXY`` (or ``--proxy``) overrides,
then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables.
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
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.stash import normalise_stash_result as _normalise_stash_result
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.titles import pick_best as _pick_best_title

BASE = "https://www.adulttime.com"
AUTH_URLS = (
    "https://www.girlsway.com/en/videos/",
    "https://www.21sextury.com/en/videos/",
    "https://www.adulttime.com/en/videos/",
)
EVILANGEL_DOMAINS = (
    "analacrobats", "analtrixxx", "buttman", "cockchokingsluts",
    "evilangel", "gapingangels", "jakemalone", "jonnidarkkoxxx",
    "latexplaytime", "pansexualx", "pantypops", "povblowjobs",
    "strapattackers", "tittycreampies", "transgressivexxx",
    "transsexualangel", "tsfactor",
)
SOURCE_DOMAINS = {
    "adulttime": "adulttime",
    "evilangel": "evilangel",
    "genderxfilms": "genderxfilms",
    "tabooheat": "tabooheat",
}
SOURCE_AUTH_URLS = {
    "adulttime": AUTH_URLS,
    "evilangel": (
        "https://www.evilangel.com/en/videos/",
        "https://www.evilangel.com/",
    ),
    "genderxfilms": (
        "https://www.genderxfilms.com/en/videos/",
        "https://www.genderxfilms.com/",
    ),
    "tabooheat": (
        "https://www.tabooheat.com/en/videos/",
        "https://www.tabooheat.com/",
    ),
}
CATALOGUES = tuple(SOURCE_DOMAINS)
HOST_CATALOGUE = {domain: "evilangel" for domain in EVILANGEL_DOMAINS}
HOST_CATALOGUE.update({
    "genderxfilms": "genderxfilms",
    "tabooheat": "tabooheat",
})
IMAGE_CDN = "https://images03-fame.gammacdn.com"
TRANSFORM_IMAGE_CDN = "https://transform.gammacdn.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "ADULTTIME_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SCENE_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?video/(?:[^/?#]+/)*?(?P<id>\d+)(?:[/?#]|$)", re.I)
GALLERY_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?photo/(?:[^/?#]+/)*?(?P<id>\d+)(?:[/?#]|$)", re.I)
PERFORMER_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?pornstar/(?:view/)?(?:[^/?#]+/)*(?P<id>\d+)(?:[/?#]|$)",
    re.I,
)
GROUP_PATH_RE = re.compile(
    r"/(?:[a-z]{2}/)?(?:dvd|movie)/(?:[^/?#]+/)*?(?P<id>\d+)(?:[/?#]|$)", re.I)
SCENE_ID_RE = re.compile(r"^\d+$")
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(
    r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")
SITE_NOISE_RE = re.compile(
    r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b(?:adult\s*time|adulttime|"
    r"21\s*sextury|burning\s*angel|burningangel|pure\s*taboo|girlsway|"
    r"devils?\s*film|joymii|female\s*submission|femalesubmission|"
    r"evil\s*angel|evilangel|gender\s*x\s*films?|genderxfilms|"
    r"taboo\s*heat|tabooheat)\b\s*"
    r"(?:[.\-]?\s*(?:com|dot\s*com))?\s*[\)\]\}]*\s*",
    re.I,
)
ENV_RE = re.compile(r"window\.env\s*=\s*(\{.*?\});", re.S)
BR_RE = re.compile(r"<\s*/?\s*br\s*/?\s*>", re.I)
TAG_RE = re.compile(r"<[^>]+>")


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


_proxy_override: Optional[str] = None
_algolia_auths: Dict[str, Dict[str, str]] = {}


def _normalize_proxy(value: Any) -> str:
    text = str(value or "").strip()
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
        "Accept": "text/html,application/json,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": referer or f"{BASE}/",
        "Origin": BASE,
    }


def _curl_text(url: str, proxy: str, data: Optional[bytes] = None,
               headers: Optional[Dict[str, str]] = None) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept: text/html,application/json,application/xhtml+xml",
        "-H", "Accept-Language: en-US,en;q=0.9",
    ]
    for name, value in (headers or _headers()).items():
        cmd.extend(["-H", f"{name}: {value}"])
    if data is not None:
        cmd.extend(["--request", "POST", "--data-binary", data.decode("utf-8")])
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or "
            "unset ADULTTIME_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout.decode("utf-8", "replace")


def _urllib_text(url: str, proxy: Optional[str], data: Optional[bytes] = None,
                 headers: Optional[Dict[str, str]] = None) -> str:
    request = urllib.request.Request(
        url, data=data, headers=headers or _headers(),
        method="POST" if data is not None else "GET")
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        open_request = opener.open
    else:
        open_request = urllib.request.urlopen
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. Set ADULTTIME_PROXY, "
            "HTTPS_PROXY or HTTP_PROXY if the site is blocked."
        ) from exc
    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def http_text(url: str, proxy: Optional[str] = None, data: Optional[bytes] = None,
              headers: Optional[Dict[str, str]] = None) -> str:
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_text(url, proxy, data, headers)
        if proxy.lower().startswith("socks"):
            raise ScraperError(
                "curl is required for SOCKS proxies; install curl or unset the "
                "proxy environment variables"
            )
        return _urllib_text(url, proxy, data, headers)
    return _urllib_text(url, None, data, headers)


def http_json(url: str, proxy: Optional[str] = None,
              data: Optional[bytes] = None,
              headers: Optional[Dict[str, str]] = None) -> Any:
    try:
        return json.loads(http_text(url, proxy, data, headers))
    except ValueError as exc:
        raise ScraperError(f"Invalid JSON from {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Algolia
# ---------------------------------------------------------------------------


def _extract_auth(markup: str) -> Dict[str, str]:
    match = ENV_RE.search(markup)
    if match:
        try:
            env = json.loads(match.group(1))
        except ValueError:
            env = {}
        algolia = ((env.get("api") or {}).get("algolia") or {})
        app_id = algolia.get("applicationID")
        api_key = algolia.get("apiKey")
        if app_id and api_key:
            return {"app_id": str(app_id), "api_key": str(api_key)}

    direct = re.search(
        r'appId\s*:\s*["\']([^"\']+)["\'][^}]*?apiKey\s*:\s*["\']([^"\']+)["\']',
        markup,
    )
    if direct:
        return {"app_id": direct.group(1), "api_key": direct.group(2)}
    raise ScraperError("Could not find Algolia credentials on the page")


def _source_for_url(value: Any) -> str:
    host = _host_name(value)
    return HOST_CATALOGUE.get(host or "", "adulttime")


def algolia_auth(source: str = "adulttime") -> Dict[str, str]:
    cached = _algolia_auths.get(source)
    if cached is not None:
        return cached
    urls = SOURCE_AUTH_URLS.get(source)
    if not urls:
        raise ScraperError(f"Unknown catalogue source: {source}")
    last_error: Optional[Exception] = None
    for url in urls:
        try:
            auth = _extract_auth(http_text(url))
            _algolia_auths[source] = auth
            return auth
        except ScraperError as exc:
            last_error = exc
    raise ScraperError(
        f"Could not find Algolia credentials for {source}: {last_error}")


def algolia_search(index: str, payload: Dict[str, Any],
                   source: str = "adulttime") -> Dict[str, Any]:
    auth = algolia_auth(source)
    domain = SOURCE_DOMAINS.get(source, "adulttime")
    origin = f"https://www.{domain}.com"
    url = (
        f"https://{auth['app_id']}-dsn.algolia.net/1/indexes/"
        f"{urllib.parse.quote(index, safe='')}/query"
    )
    headers = {
        "Content-Type": "application/json",
        "X-Algolia-Application-Id": auth["app_id"],
        "X-Algolia-API-Key": auth["api_key"],
        "Referer": f"{origin}/",
        "Origin": origin,
        "User-Agent": USER_AGENT,
    }
    body = json.dumps(payload).encode("utf-8")
    result = http_json(url, data=body, headers=headers)
    if not isinstance(result, dict):
        raise ScraperError("Unexpected Algolia response")
    return result


def _match_score(value: Any, query: str) -> int:
    query_text = normalize_title(str(query or ""))
    text = normalize_title(str(value or ""))
    if not query_text:
        return 0
    if text == query_text:
        return 0
    if text.startswith(query_text):
        return 1
    if query_text in text:
        return 2
    query_words = set(query_text.split())
    words = set(text.split())
    if query_words and query_words <= words:
        return 3
    return 10 - min(len(query_words & words), 9)


def _dedupe_hits(hits: Iterable[Dict[str, Any]],
                 key: str) -> List[Dict[str, Any]]:
    seen = set()
    result = []
    for hit in hits:
        value = hit.get(key)
        if value not in (None, ""):
            if value in seen:
                continue
            seen.add(value)
        result.append(hit)
    return result


def _search_all_hits(index: str, payload: Dict[str, Any]
                     ) -> List[Dict[str, Any]]:
    hits: List[Dict[str, Any]] = []
    for source in CATALOGUES:
        try:
            result = algolia_search(index, payload, source=source)
        except ScraperError:
            if source == "adulttime":
                raise
            continue
        hits.extend(hit for hit in result.get("hits") or []
                    if isinstance(hit, dict))
    return hits


def _lookup_by_id(index: str, payload: Dict[str, Any],
                  source: Optional[str] = None) -> Optional[Dict[str, Any]]:
    sources = [source] if source else list(CATALOGUES)
    for current in sources:
        try:
            result = algolia_search(index, payload, source=current)
        except ScraperError:
            if current == "adulttime":
                raise
            continue
        hits = [hit for hit in result.get("hits") or []
                if isinstance(hit, dict)]
        if hits:
            hit = dict(hits[0])
            hit["_catalogue"] = current
            return hit
    return None


def scene_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    hits = _search_all_hits("all_scenes", {
        "query": query,
        "hitsPerPage": max(1, min(limit * 3, 100)),
        "attributesToHighlight": [],
    })
    hits = _dedupe_hits(hits, "clip_id")
    hits.sort(key=lambda hit: _match_score(hit.get("title"), query))
    return hits[:limit]


def scene_by_id(clip_id: str, source: Optional[str] = None
                ) -> Optional[Dict[str, Any]]:
    return _lookup_by_id("all_scenes", {
        "query": "",
        "filters": f"clip_id:{clip_id}",
        "hitsPerPage": 1,
        "attributesToHighlight": [],
    }, source=source)


def performer_search(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    hits = _search_all_hits("all_actors_latest_desc", {
        "query": query,
        "hitsPerPage": max(1, min(limit * 3, 100)),
        "attributesToHighlight": [],
    })
    hits = _dedupe_hits(hits, "actor_id")
    hits.sort(key=lambda hit: _match_score(hit.get("name"), query))
    return hits[:limit]


def performer_by_id(actor_id: str, source: Optional[str] = None
                    ) -> Optional[Dict[str, Any]]:
    return _lookup_by_id("all_actors_latest_desc", {
        "query": "",
        "filters": f"actor_id:{actor_id}",
        "hitsPerPage": 1,
        "attributesToHighlight": [],
    }, source=source)


def photoset_by_id(set_id: str, source: Optional[str] = None
                   ) -> Optional[Dict[str, Any]]:
    return _lookup_by_id("all_photosets", {
        "query": "",
        "filters": f"set_id:{set_id}",
        "hitsPerPage": 1,
        "attributesToHighlight": [],
    }, source=source)


def movie_by_id(movie_id: str, source: Optional[str] = None
                ) -> Optional[Dict[str, Any]]:
    return _lookup_by_id("all_movies", {
        "query": "",
        "filters": f"movie_id:{movie_id}",
        "hitsPerPage": 1,
        "attributesToHighlight": [],
    }, source=source)


def movie_scenes(movie_id: str, source: str = "adulttime"
                 ) -> List[Dict[str, Any]]:
    try:
        result = algolia_search("all_scenes", {
            "query": "",
            "filters": f"movie_id:{movie_id}",
            "hitsPerPage": 100,
            "attributesToHighlight": [],
            "attributesToRetrieve": ["release_date"],
        }, source=source)
    except ScraperError:
        return []
    return [hit for hit in result.get("hits") or [] if isinstance(hit, dict)]


# ---------------------------------------------------------------------------
# Parsing helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any) -> str:
    text = BR_RE.sub("\n", str(value or ""))
    text = TAG_RE.sub(" ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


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
    text = SITE_NOISE_RE.sub(" ", text)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    return EDGE_SEPARATORS_RE.sub("", text).strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


# Studio overrides from the Adult Time network catalogue. The API's
# studio_name/mainChannel/serie_name differ from StashDB's naming for several
# channels and networks.
CHANNEL_NAME_MAP = {
    "Adam And Eve Pictures": "Adam & Eve Pictures",
    "Addicted2Girls": "Addicted 2 Girls",
    "Age & Beauty": "Age and Beauty",
    "Black Money Erotica": "Adult Time x Black Money Erotica",
    "Bratty Sis": "Adult Time x Bratty Sis",
    "Chaos Men": "ChaosMen",
    "Cuck Hunter": "Adult Time x Cuck Hunter",
    "Deepthroat Frenzy": "Deep Throat Frenzy",
    "F.U.T.A. Sentai Squad": "F.U.T.A Sentai Squad",
    "ForbVR": "Forbidden",
    "Frameleaks": "Adult Time x Frameleaks",
    "Gay Hoopla": "GAYHOOPLA",
    "GenderX Films": "GenderXFilms",
    "GotFilled": "Got Filled",
    "Heteroflexible": "HeteroFlexible",
    "Holy Matri-Moly": "Holy Matri-moly!",
    "Horny Household": "Adult Time x Horny Household",
    "Hussie Pass": "Adult Time x Hussie Pass",
    "It'sPOV": "It's POV",
    "JOI Mom": "J.O.I Mom",
    "Lady Lazarus": "Adult Time x Lady Lazarus",
    "LesbianX": "Adult Time x LesbianX",
    "LucidFlix": "Adult Time x LucidFlix",
    "Luke's POV": "LukesPOV",
    "Lust Reality": "LustReality",
    "Mommy\u2019s Boy": "Mommy's Boy",
    "Mother Fucker XXX": "Motherfucker XXX",
    "Mr. Lucky POV": "Mr. LuckyPOV",
    "Naked Sword": "NakedSword",
    "Nubiles Porn Network": "Nubiles Porn (Network)",
    "Only3X": "Only 3x",
    "Only3X VR": "Only 3x VR",
    "PEGHIM": "Peg Him",
    "Pure TS": "PureTS",
    "Raw Attack": "RawAttack",
    "Real Hot VR": "RealHotVR",
    "SinfulXXX": "Sinful XXX",
    "Slayed": "Adult Time x Slayed",
    "SugarBabes TV": "Sugar Babes.TV",
    "Taboo Heat": "Adult Time x Taboo Heat",
    "Tough Love X": "ToughLoveX",
    "TS POV": "TSPOV",
    "TSVirtualLovers": "TS Virtual Lovers",
    "Virtual Real Gay": "VirtualRealGay",
    "Virtual Real Porn": "VirtualRealPorn",
    "Virtual Real Trans": "VirtualRealTrans",
    "VirtualXPorn": "Virtual X Porn",
    "Vixen": "Adult Time x Vixen",
    "VR Sexperts": "VRSexperts",
}

SERIE_NAME_MAP = {
    "20 Questions": "20 Random Questions With",
    "Oopsie": "Oopsie!",
    "Transfixed Muses": "Transfixed",
}

SITE_MAP = {
    "AdultTimePilots": "Adult Time Pilots",
    "agentredgirl": "Agent Red Girl",
    "asmrfantasy": "ASMR Fantasy",
    "bethecuck": "Be the Cuck",
    "devilstgirls": "Devil's Tgirls",
    "girlsunderarrest": "Girls Under Arrest",
    "grinders-channel": "Grinders",
    "howwomenorgasm-channel": "How Women Orgasm",
    "officemsconduct-channel": "Transfixed",
    "SuperHornyFunTime": "Super Horny Fun Time",
}

# Brand studio names for sites whose photoset/group records omit mainChannel.
SITE_STUDIO_MAP = {
    "addicted2girls": "Addicted 2 Girls",
    "allblackx": "AllBlackX",
    "biphoria": "Biphoria",
    "blowpass": "Blowpass",
    "burningangel": "Burning Angel",
    "chaosmen": "ChaosMen",
    "dfxtra": "DFXtra",
    "diabolic": "Diabolic",
    "disruptivefilms": "Disruptive Films",
    "evilangel": "Evil Angel",
    "filthykings": "Filthy Kings",
    "gangbangcreampie": "Gangbang Creampie",
    "genderxfilms": "GenderXFilms",
    "girlfriendsfilms": "Girlfriends Films",
    "hardx": "HardX",
    "interracialvision": "InterracialVision",
    "lesbianx": "Adult Time x LesbianX",
    "lethalhardcore": "Lethal Hardcore",
    "lethalhardcorevr": "Lethal Hardcore VR",
    "mommyblowsbest": "Mommy Blows Best",
    "onlyteenblowjobs": "Only Teen Blowjobs",
    "pridestudios": "Pride Studios",
    "tabooheat": "Adult Time x Taboo Heat",
    "throated": "Throated",
    "wicked": "Wicked",
    "zerotolerancefilms": "Zero Tolerance Films",
}

SITENAME_PRETTY_MAP = {"Devilstgirls": "Devil's Tgirls"}

SERIE_STUDIOS = {
    "Accidental Gangbang", "Casey: A True Story", "Daddy's Girl", "Feed Me",
    "Future Darkly", "Go Stuck Yourself", "How Women Orgasm", "LeTS Be Bad",
    "Mommy's Boy", "Oopsie", "Perspective", "Poly Family Life",
    "Sister Trick", "Sweet Sweet Sally Mae", "Teen Overload",
    "Teenage Lesbian", "The Mike and Joanna Show", "Tomboyish", "Up Close",
    "Up Close VR", "Women's World",
}

NETWORK_PARENTS = {
    "21 Naturals": "21 Naturals (Network)",
    "21 Sextreme": "21 Sextreme (Network)",
    "21 Sextury": "21 Sextury (Network)",
    "Adult Time Originals": "Adult Time Originals",
    "AgentRedGirl": "Adult Time (Network)",
    "Blow Me POV": "Pegas Productions",
    "Devil's Film": "Devil's Film (Network)",
    "Fame Digital": "Fame Digital",
    "Fantasy Massage": "Fantasy Massage (Network)",
    "Girlfriends Films": "Girlfriends Films",
    "Girlsway": "Girlsway (Network)",
    "Heteroflexible": "Adult Time Originals",
    "Joymii": "Adult Time (Network)",
    "MixedX": "Adult Time (Network)",
    "Model Time": "Adult Time (Network)",
    "ModernDaySins": "Adult Time Originals",
    "Pure Taboo": "Adult Time Originals",
    "Transfixed": "Adult Time Originals",
    "Vivid": "Vivid",
}

SITE_ALIASES = {
    "atladdicted2girls": "addicted2girls",
    "atladdicted2girls-channel": "addicted2girls",
    "ataddicted2girls": "addicted2girls",
    "allblackx-channel": "allblackx",
    "atallblackx": "allblackx",
    "atlbiphoria-channel": "biphoria",
    "atbiphoria": "biphoria",
    "blowpass-channel": "blowpass",
    "atblowpass": "blowpass",
    "atlchaosmen": "chaosmen",
    "atlchaosmen-channel": "chaosmen",
    "atchaosmen": "chaosmen",
    "dfxtra-channel": "dfxtra",
    "atdfxtra": "dfxtra",
    "atldiabolic": "diabolic",
    "atldiabolic-channel": "diabolic",
    "atdiabolic": "diabolic",
    "atldisruptivefilms": "disruptivefilms",
    "atldisruptivefilms-channel": "disruptivefilms",
    "atdisruptivefilms": "disruptivefilms",
    "atlevilangel": "evilangel",
    "atlevilangel-channel": "evilangel",
    "atevilangel": "evilangel",
    "evilangelfilms-channel": "evilangel",
    "atlfilthykings": "filthykings",
    "atlfilthykings-channel": "filthykings",
    "atfilthykings": "filthykings",
    "futaworld-at": "futaworld",
    "gangbangcreampie-channel": "gangbangcreampie",
    "atlgenderx": "genderxfilms",
    "atlgenderx-channel": "genderxfilms",
    "atgenderxfilms": "genderxfilms",
    "genderxpartners": "genderxfilms",
    "genderxpartners-channel": "genderxfilms",
    "genderxfilms-channel": "genderxfilms",
    "atlgirlfriendsfilms": "girlfriendsfilms",
    "atlgirlfriendsfilms-channel": "girlfriendsfilms",
    "atgirlfriendsfilms": "girlfriendsfilms",
    "atlhardx": "hardx",
    "atlhardx-channel": "hardx",
    "athardx": "hardx",
    "atlinterracialvision": "interracialvision",
    "atlinterracialvision-channel": "interracialvision",
    "interracialvision": "interracialvision",
    "atllesbianx": "lesbianx",
    "atllesbianx-channel": "lesbianx",
    "lesbianxat": "lesbianx",
    "atllethalhardcore": "lethalhardcore",
    "atllethalhardcore-channel": "lethalhardcore",
    "atlethalhardcore": "lethalhardcore",
    "atllethalhardcorevr": "lethalhardcorevr",
    "atllethalhardcorevr-channel": "lethalhardcorevr",
    "atlethalhardcorevr": "lethalhardcorevr",
    "atlmommyblowsbest": "mommyblowsbest",
    "atlmommyblowsbest-channel": "mommyblowsbest",
    "atmommyblowsbest": "mommyblowsbest",
    "atlonlyteenblowjobs": "onlyteenblowjobs",
    "atlonlyteenblowjobs-channel": "onlyteenblowjobs",
    "atonlyteenblowjobs": "onlyteenblowjobs",
    "atlpridestudios": "pridestudios",
    "atlpridestudios-channel": "pridestudios",
    "atpridestudios": "pridestudios",
    "atltabooheat": "tabooheat",
    "atltabooheat-channel": "tabooheat",
    "attabooheat": "tabooheat",
    "atlthroated": "throated",
    "atlthroated-channel": "throated",
    "atthroated": "throated",
    "atlwicked": "wicked",
    "atlwicked-channel": "wicked",
    "atwicked": "wicked",
    "atlzerotolerance": "zerotolerancefilms",
    "atlzerotolerance-channel": "zerotolerancefilms",
    "atzerotolerancefilms": "zerotolerancefilms",
}

PUBLIC_DOMAINS = {
    "21naturals", "21sextreme", "21sextury", "3dgspot", "65inchhugeasses",
    "accidentalgangbang", "addicted2girls", "adulttime", "adulttimepilots",
    "ageandbeauty", "agentredgirl", "alettaoceanempire",
    "allblackx", "allgirlmassage", "analacrobats", "analteenangels",
    "analtrixxx", "asmrfantasy", "assholefever", "bethecuck",
    "bigfatcreampie", "biphoria", "blackwhitefuckfest", "blowmepov",
    "blowpass", "brandnewfaces", "burningangel", "bushybushy", "buttman",
    "caughtfapping", "chaosmen", "clubfantasymassage",
    "cockchokingsluts", "coupleswapping", "cumshotoasis", "currycreampie",
    "devilsfilm", "devilsfilmparodies", "devilsgangbangs", "devilstgirls",
    "dfxtra", "diabolic", "disruptivefilms", "dpfanatics", "evilangel",
    "extremepickups", "famedigital", "familysexmassage", "fantasymassage",
    "femalesubmission", "femboyish", "filthykings", "footsiebabes",
    "forbvr", "forbiddenseductions", "futasentaisquad", "futaworld",
    "gangbangcreampie", "gapingangels", "genderxfilms", "getupclose",
    "girlcore", "girlfriendsfilms", "girlstryanal", "girlsunderarrest",
    "girlsway", "girlswhofuckgirls", "givemeteens", "gostuckyourself",
    "grannyghetto", "hairyundies", "hardx", "hentaisexschool",
    "heteroflexible", "howmenorgasm", "howwomenorgasm",
    "interracialvision", "isthisreal", "jakemalone", "jerk-buddies",
    "joimom", "jonnidarkkoxxx", "joymii", "kissmefuckme", "ladygonzo",
    "latexplaytime", "lesbianx", "lethalhardcore", "lethalhardcorevr",
    "lezbebad", "lezcuties", "lowartfilms", "massage-parlor",
    "milkingtable", "mixedx", "modeltime", "moderndaysins", "momisamilf",
    "mommyblowsbest", "mommysboy", "mommysgirl", "motherfuckerxxx",
    "muses", "myteenoasis", "nastystepfamily", "nudefightclub",
    "nurumassage", "onlyteenblowjobs", "oopsie", "oopsieanimated",
    "orgytrain", "outofthefamily", "pansexualx", "pantypops", "peternorth",
    "petited", "povblowjobs", "povmassage", "povthis", "prettydirty",
    "pridestudios", "puretaboo", "sabiendemonia", "sextapelesbians",
    "shapeofbeauty", "shewantshim", "silverstonedvd", "silviasaint",
    "sistertrick", "soapymassage", "squirtalicious", "squirtinglesbian",
    "strapattackers", "superhornyfuntime", "tabooheat", "taboovrporn",
    "teensneaks", "thebrats", "throated", "tittycreampies", "toywithme",
    "transfixed", "transgressivefilms", "transgressivexxx",
    "transsexualangel", "transsexualroadtrip", "trickyspa", "truelesbian",
    "tsfactor", "upclosevr", "vivid", "vividclassic", "webyoung",
    "welikegirls", "wheretheboysarent", "whiteghetto", "wicked",
    "wolfwagner", "zerotolerancefilms",
}


def _host_name(value: Any) -> Optional[str]:
    if not value:
        return None
    host = (urllib.parse.urlsplit(str(value)).hostname or "").lower()
    if not host:
        return None
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) >= 2:
        return parts[-2]
    return host


def _normalised_site(site: Any) -> str:
    text = str(site or "").strip().lower()
    return SITE_ALIASES.get(text, text)


def _domain_for(hit: Dict[str, Any], preferred: Optional[str] = None) -> str:
    available = [_normalised_site(site)
                 for site in hit.get("availableOnSite") or []]
    if preferred:
        pref = _normalised_site(preferred)
        if pref in available:
            return pref
    for site in available:
        if site in PUBLIC_DOMAINS:
            return site
    if preferred:
        return _normalised_site(preferred)
    # Channels without a separate public freetour site (including partner
    # channels such as Vixen and internal Adult Time channels) are canonically
    # browsable on adulttime.com.
    return "adulttime"


EVILANGEL_NOT_CHILDREN = {"Evil Angel", "LeWood"}
EVILANGEL_CHANNEL_NAME_MAP = {
    "AnalPlaytime": "Anal Acrobats",
    "Anal Trixxx": "AnalTriXXX",
    "Belladonna": "Belladonna Entertainment",
    "Christoph Clark": "Christoph Clark Online",
    "Jonni Darkko": "Jonni Darkko XXX",
    "LatexPlaytime": "Latex Playtime",
    "Le Wood": "LeWood",
    "Secret Crush": "Secret Crush",
    "Evil Angel": "Evil Angel",
    "Evil Angel Films": "Evil Angel",
}
EVILANGEL_SERIE_NAME_MAP = {
    "TransPlaytime": "TS Playground",
    "XXXmailed": "Blackmailed",
    "Anal.Oil.Latex.": "Latex Playtime",
}
EVILANGEL_SITE_MAP = {
    "iloveblackshemales": "I Love Black Shemales",
    "johnleslie": "John Leslie",
    "lexingtonsteele": "Lexington Steele",
    "nachovidalhardcore": "Nacho Vidal Hardcore",
    "pansexualx": "PansexualX",
    "pantypops": "Panty Pops",
    "povblowjobs": "POV Blowjobs",
    "roccosiffredi": "Rocco Siffredi",
    "shemaleidol": "Shemale Idol",
    "sheplayswithhercock": "She Plays With Her Cock",
    "strapattackers": "Strap Attackers",
    "tittycreampies": "Titty Creampies",
    "transgressivexxx": "TransgressiveXXX",
    "tsfactor": "TS Factor",
}
EVILANGEL_MAIN_CHANNELS = {
    "Aiden Riley", "Buttman", "Christoph's Big Natural Tits",
    "Cock Choking Sluts", "Euro Angels", "Gaping Angels", "Jake Malone",
    "Kevin Moore", "Transsexual Angel", "TransgressiveXXX",
}
PARTNER_STUDIOS = {
    "3rdDegreeFilms": "3rd Degree",
    "Addicted2Girls": "Addicted 2 Girls",
    "AdultTime": "Adult Time",
    "Adulttime": "Adult Time",
    "ASGmax": "ASGmax Originals",
    "Chaos Men": "ChaosMen",
    "Chaosmen": "ChaosMen",
    "Gloryhole": "GloryHole",
    "Hardx": "HardX",
    "ZeroToleranceFilms": "Zero Tolerance Films",
}


def _is_evilangel_hit(hit: Dict[str, Any]) -> bool:
    if str(hit.get("network_id") or "") == "8":
        return True
    network = "".join(str(hit.get("network_name") or "").split()).lower()
    if network == "evilangel":
        return True
    sites = {str(site or "").strip().lower()
             for site in hit.get("availableOnSite") or []}
    return bool(sites & set(EVILANGEL_DOMAINS))


def _is_genderx_hit(hit: Dict[str, Any]) -> bool:
    sites = {str(site or "").strip().lower()
             for site in hit.get("availableOnSite") or []}
    if sites & {"genderxfilms", "genderxpartners", "genderxfilms-channel",
                "genderxpartners-channel", "atlgenderx-channel",
                "atlgenderx"}:
        return True
    if str(hit.get("sitename") or "").strip().lower() in (
            "genderxfilms", "genderxpartners"):
        return True
    network = "".join(str(hit.get("network_name") or "").split()).lower()
    return network in ("genderx", "genderxfilms")


def _evilangel_studio(hit: Dict[str, Any]) -> Optional[str]:
    available_on = [str(site) for site in hit.get("availableOnSite") or []]
    main_channel = (hit.get("mainChannel") or {}).get("name")
    serie_name = hit.get("serie_name")
    if serie_name == "She-Male Idol":
        return "Shemale Idol"
    site_match = next(
        (site for site in EVILANGEL_SITE_MAP if site in available_on), None)
    if site_match:
        return EVILANGEL_SITE_MAP[site_match]
    if serie_name in EVILANGEL_SERIE_NAME_MAP or serie_name in (
            "PansexualX", "Panty Pops"):
        return EVILANGEL_SERIE_NAME_MAP.get(serie_name, serie_name)
    main_name = main_channel.strip() if isinstance(main_channel, str) else None
    if main_name in EVILANGEL_CHANNEL_NAME_MAP:
        return EVILANGEL_CHANNEL_NAME_MAP[main_name]
    if main_name in EVILANGEL_MAIN_CHANNELS:
        return main_name
    channel_names = {
        str(item.get("name") or "")
        for item in hit.get("channels") or [] if isinstance(item, dict)
    }
    for director in ("Joey Silvera", "Mike Adriano"):
        if director in channel_names:
            return director
    movie_desc = hit.get("movie_desc") or hit.get("description")
    if movie_desc and "BAM Visions" in str(movie_desc):
        return "BAM Visions"
    return None


def _partner_studio(hit: Dict[str, Any]) -> Optional[str]:
    for channel in hit.get("channels") or []:
        if not isinstance(channel, dict):
            continue
        if channel.get("type") == "Partner Channel":
            name = (channel.get("name") or "").strip()
            if name and name != "Bonus Content":
                return PARTNER_STUDIOS.get(name, name)
    return None


def _fix_evilangel_text(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    return re.sub(r"(?<=[a-z])Trans", "ts", text)


def determine_studio(hit: Dict[str, Any]) -> Optional[str]:
    available_on = hit.get("availableOnSite") or []
    main_channel = (hit.get("mainChannel") or {}).get("name")
    network_name = hit.get("network_name")
    serie_name = hit.get("serie_name")
    sitename_pretty = hit.get("sitename_pretty")
    if _is_evilangel_hit(hit):
        return _evilangel_studio(hit)
    if _is_genderx_hit(hit):
        return _partner_studio(hit) or "GenderXFilms"
    if serie_name in SERIE_NAME_MAP or serie_name in SERIE_STUDIOS:
        return SERIE_NAME_MAP.get(serie_name, serie_name)
    for site in available_on:
        if site in SITE_MAP:
            return SITE_MAP[site]
    for site in available_on:
        mapped = SITE_STUDIO_MAP.get(_normalised_site(site))
        if mapped:
            return mapped
    if network_name in ("Adult Time Films",):
        return network_name
    if sitename_pretty in SITENAME_PRETTY_MAP or sitename_pretty in (
            "Devil's Film", "Transfixed"):
        return SITENAME_PRETTY_MAP.get(sitename_pretty, sitename_pretty)
    if main_channel:
        return CHANNEL_NAME_MAP.get(main_channel, main_channel)
    return None


def determine_parent(hit: Dict[str, Any], studio_name: Optional[str]) -> Optional[str]:
    if _is_evilangel_hit(hit):
        if not studio_name or studio_name in EVILANGEL_NOT_CHILDREN:
            return None
        return "Evil Angel"
    parent = NETWORK_PARENTS.get(hit.get("network_name") or "")
    if not parent or parent == studio_name:
        return None
    return parent


def scene_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if SCENE_ID_RE.fullmatch(text):
        return text
    match = SCENE_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find an Adult Time scene id in {value!r}")


def gallery_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if SCENE_ID_RE.fullmatch(text):
        return text
    match = GALLERY_PATH_RE.search(text) or SCENE_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find an Adult Time gallery id in {value!r}")


def performer_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if SCENE_ID_RE.fullmatch(text):
        return text
    match = PERFORMER_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find an Adult Time performer id in {value!r}")


def group_id_from(value: Any) -> str:
    text = str(value or "").strip()
    if SCENE_ID_RE.fullmatch(text):
        return text
    match = GROUP_PATH_RE.search(text)
    if match:
        return match.group("id")
    raise ScraperError(f"Could not find an Adult Time group id in {value!r}")


def _scene_url(hit: Dict[str, Any], preferred: Optional[str] = None) -> str:
    domain = _domain_for(hit, preferred)
    sitename = hit.get("sitename") or domain
    url_title = hit.get("url_title") or ""
    clip_id = hit.get("clip_id") or hit.get("objectID") or ""
    if url_title:
        return f"https://www.{domain}.com/en/video/{sitename}/{url_title}/{clip_id}"
    return f"https://www.{domain}.com/en/video/{sitename}/{clip_id}"


def _gallery_url(hit: Dict[str, Any], preferred: Optional[str] = None) -> str:
    domain = _domain_for(hit, preferred)
    url_title = hit.get("url_title") or ""
    set_id = hit.get("set_id") or hit.get("photoset_id") or ""
    return f"https://www.{domain}.com/en/photo/{url_title}/{set_id}"


def _group_url(hit: Dict[str, Any], preferred: Optional[str] = None) -> str:
    domain = _domain_for(hit, preferred)
    url_title = hit.get("url_title") or ""
    movie_id = hit.get("movie_id") or ""
    return f"https://www.{domain}.com/en/movie/{url_title}/{movie_id}"


def _performer_url(hit: Dict[str, Any], preferred: Optional[str] = None) -> str:
    domain = _domain_for(hit, preferred)
    url_name = hit.get("url_name") or ""
    actor_id = hit.get("actor_id") or ""
    return f"https://www.{domain}.com/en/pornstar/view/{url_name}/{actor_id}"


def _scene_image(hit: Dict[str, Any]) -> Optional[str]:
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict):
        return None
    best: Optional[str] = None
    for group in ("nsfw", "sfw"):
        top = ((pictures.get(group) or {}).get("top") or {})
        if isinstance(top, dict):
            for value in top.values():
                if value:
                    best = str(value)
    if not best:
        for key in ("1920x1080", "1280x720", "960x544", "485x270", "307x224"):
            if pictures.get(key):
                best = str(pictures[key])
                break
    if not best:
        return None
    return f"{IMAGE_CDN}/movies{best}" if best.startswith("/") else best


def _performer_image(hit: Dict[str, Any]) -> Optional[str]:
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict) or not pictures:
        return None
    value = list(pictures.values())[-1]
    if not value:
        return None
    return f"{IMAGE_CDN}/actors{value}" if str(value).startswith("/") else str(value)


def _performer_ref(actor: Dict[str, Any],
                   preferred: Optional[str] = None) -> Dict[str, str]:
    name = _clean_text(actor.get("name"))
    if not name:
        return {}
    ref = {"name": name}
    if actor.get("url_name") and actor.get("actor_id"):
        ref["url"] = _performer_url(actor, preferred)
    return ref


def _studio_for_hit(hit: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    studio_name = _clean_text(determine_studio(hit)) or _clean_text(
        hit.get("studio_name")
        or (hit.get("mainChannel") or {}).get("name")
        or hit.get("sitename_pretty")
    )
    if not studio_name:
        return None
    studio: Dict[str, Any] = {"name": studio_name}
    parent = determine_parent(hit, studio_name)
    if parent:
        studio["parent"] = {"name": parent}
    return studio


def parse_scene(hit: Dict[str, Any],
                source_url: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(hit, dict):
        raise ScraperError("Unexpected scene payload")
    clip_id = str(hit.get("clip_id") or "").strip()
    title = _clean_text(hit.get("title"))
    if not clip_id or not title:
        raise ScraperError("Scene payload has no id or title")

    preferred = _host_name(source_url)
    performer_domain = preferred or _domain_for(hit)
    details = _clean_text(hit.get("description")) or None
    if details and _is_evilangel_hit(hit):
        details = _fix_evilangel_text(details)
    if details and normalize_title(details) == normalize_title(title):
        details = None

    performers = []
    for actor in hit.get("actors") or []:
        if isinstance(actor, dict):
            ref = _performer_ref(actor, performer_domain)
            if ref:
                performers.append(ref)

    tags = []
    for item in hit.get("categories") or []:
        if isinstance(item, dict):
            tags.append(item.get("name") or "")
        elif item:
            tags.append(str(item))
    tags.extend(str(value) for value in hit.get("content_tags") or [])
    tag_names = _dedupe(tags)

    duration = hit.get("length")
    if not isinstance(duration, int):
        duration = _parse_duration(hit.get("clip_length"))

    return _without_empty({
        "title": title,
        "code": clip_id,
        "url": source_url or _scene_url(hit, preferred),
        "date": hit.get("release_date"),
        "image": _scene_image(hit),
        "details": details,
        "duration": duration if duration and duration >= 10 else None,
        "studio": _studio_for_hit(hit),
        "performers": performers,
        "tags": _normalise_tag_list(tag_names),
    })


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


def _parse_duration(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if re.fullmatch(r"\d+(?::\d+)+", text):
        total = 0
        for part in text.split(":"):
            total = total * 60 + int(part)
        return total
    return None


def _height_to_cm(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.match(r"(\d+)\s*['\u2032]\s*(\d+)", text)
    if match:
        feet, inches = int(match.group(1)), int(match.group(2))
        return round((feet * 12 + inches) * 2.54)
    match = re.match(r"(\d+)\s*cm", text, re.I)
    return int(match.group(1)) if match else None


def _weight_to_kg(value: Any) -> Optional[int]:
    text = str(value or "").strip()
    match = re.match(r"(\d+(?:\.\d+)?)\s*lbs?", text, re.I)
    if match:
        return round(float(match.group(1)) * 0.45359237)
    match = re.match(r"(\d+(?:\.\d+)?)\s*kg", text, re.I)
    return round(float(match.group(1))) if match else None


def parse_performer(hit: Dict[str, Any],
                    source_url: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(hit, dict):
        raise ScraperError("Unexpected performer payload")
    name = _clean_text(hit.get("name"))
    if not name:
        raise ScraperError("Performer payload has no name")
    attributes = hit.get("attributes") or {}
    height = _height_to_cm(attributes.get("height"))
    weight = _weight_to_kg(attributes.get("weight"))
    preferred = _host_name(source_url)
    performer_url = None
    if hit.get("url_name") and hit.get("actor_id"):
        performer_url = source_url or _performer_url(hit, preferred)
    performer: Dict[str, Any] = {
        "name": name,
        "url": performer_url,
        "image": _performer_image(hit),
        "details": _clean_text(hit.get("description")) or None,
        "gender": str(hit.get("gender") or "").upper() or None,
        "aliases": _clean_text(attributes.get("alternate_names")) or None,
        "eye_color": _clean_text(attributes.get("eye_color")) or None,
        "hair_color": _clean_text(attributes.get("hair_color")) or None,
        "ethnicity": _clean_text(attributes.get("ethnicity")) or None,
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "country": _clean_text(attributes.get("home")) or None,
    }
    return _without_empty(performer)


def _gallery_picture(hit: Dict[str, Any]) -> Optional[str]:
    picture = hit.get("picture")
    if not picture:
        return None
    text = str(picture)
    if text.startswith("http://") or text.startswith("https://"):
        return text
    if text.startswith("/"):
        return f"{TRANSFORM_IMAGE_CDN}/photo_set{text}"
    return f"{TRANSFORM_IMAGE_CDN}/photo_set/{text}"


def parse_gallery(hit: Dict[str, Any],
                  source_url: Optional[str] = None) -> Dict[str, Any]:
    if not isinstance(hit, dict):
        raise ScraperError("Unexpected gallery payload")
    title = _clean_text(hit.get("photoset_name") or hit.get("title"))
    if not title:
        raise ScraperError("Gallery payload has no title")
    preferred = _host_name(source_url)
    performer_domain = preferred or _domain_for(hit)
    details = _clean_text(hit.get("description")) or None
    if details and _is_evilangel_hit(hit):
        details = _fix_evilangel_text(details)
    gallery: Dict[str, Any] = {
        "title": title,
        "details": details,
        "url": source_url or _gallery_url(hit, preferred),
        "date": hit.get("date_online") or hit.get("release_date"),
        "studio": _studio_for_hit(hit),
    }
    set_id = hit.get("set_id") or hit.get("photoset_id")
    if set_id:
        gallery["code"] = str(set_id)
    tags = []
    for item in hit.get("categories") or []:
        if isinstance(item, dict):
            tags.append(item.get("name") or "")
        elif item:
            tags.append(str(item))
    tags.extend(str(value) for value in hit.get("content_tags") or [])
    tag_names = _dedupe(tags)
    if tag_names:
        gallery["tags"] = _normalise_tag_list(tag_names)
    actors = hit.get("actors") or []
    performers = []
    for actor in actors:
        if isinstance(actor, dict):
            ref = _performer_ref(actor, performer_domain)
            if ref:
                performers.append(ref)
    if performers:
        gallery["performers"] = performers
    directors = [item.get("name") for item in hit.get("directors") or []
                 if isinstance(item, dict) and item.get("name")]
    if directors:
        gallery["photographer"] = ", ".join(directors)
    return _without_empty(gallery)


def parse_group(hit: Dict[str, Any],
                source_url: Optional[str] = None,
                catalogue: str = "adulttime") -> Dict[str, Any]:
    if not isinstance(hit, dict):
        raise ScraperError("Unexpected group payload")
    title = _clean_text(hit.get("title"))
    if not title:
        raise ScraperError("Group payload has no title")
    preferred = _host_name(source_url)
    movie_id = str(hit.get("movie_id") or "")
    dates = [str(scene.get("release_date"))
             for scene in movie_scenes(movie_id, catalogue)
             if scene.get("release_date")]
    synopsis = _clean_text(hit.get("description")) or None
    if synopsis and _is_evilangel_hit(hit):
        synopsis = _fix_evilangel_text(synopsis)
    group: Dict[str, Any] = {
        "name": title,
        "url": source_url or _group_url(hit, preferred),
        "date": max(dates) if dates else hit.get("date_created"),
        "synopsis": synopsis,
        "studio": _studio_for_hit(hit),
    }
    length = hit.get("length")
    if isinstance(length, int) and length > 0:
        group["duration"] = str(length)
    directors = [item.get("name") for item in hit.get("directors") or []
                 if isinstance(item, dict) and item.get("name")]
    if directors:
        group["director"] = ", ".join(directors)
    if cover_path := hit.get("cover_path"):
        front = (
            f"{TRANSFORM_IMAGE_CDN}/movies{cover_path}_front_400x625.jpg"
            "?width=450&height=636"
        )
        back = (
            f"{TRANSFORM_IMAGE_CDN}/movies{cover_path}_back_400x625.jpg"
            "?width=450&height=636"
        )
        group["front_image"] = front
        group["back_image"] = back
    tags = []
    for item in hit.get("categories") or []:
        if isinstance(item, dict):
            tags.append(item.get("name") or "")
        elif item:
            tags.append(str(item))
    tags.extend(str(value) for value in hit.get("content_tags") or [])
    tag_names = _dedupe(tags)
    if tag_names:
        group["tags"] = _normalise_tag_list(tag_names)
    return _without_empty(group)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _lookup_scene(value: Any, clip_id: str) -> Optional[Dict[str, Any]]:
    text = str(value or "").strip()
    source = _source_for_url(text) if text.startswith("http") else None
    if source and source != "adulttime":
        try:
            hit = scene_by_id(clip_id, source=source)
        except ScraperError:
            hit = None
        if hit:
            return hit
        return scene_by_id(clip_id, source="adulttime")
    if source == "adulttime":
        return scene_by_id(clip_id, source="adulttime")
    return scene_by_id(clip_id)


def fetch_scene(value: Any) -> Dict[str, Any]:
    clip_id = scene_id_from(value)
    hit = _lookup_scene(value, clip_id)
    if not hit:
        raise ScraperError(f"Scene {clip_id} was not found")
    source = str(value).strip() if str(value or "").startswith("http") else None
    return parse_scene(hit, source)


def _lookup_photoset(set_id: str, source: Optional[str]) -> Optional[Dict[str, Any]]:
    if source and source != "adulttime":
        try:
            hit = photoset_by_id(set_id, source=source)
        except ScraperError:
            hit = None
        if hit:
            return hit
        return photoset_by_id(set_id)
    return photoset_by_id(set_id, source=source)


def fetch_gallery(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    gallery_id = gallery_id_from(text)
    source = _source_for_url(text) if text.startswith("http") else None
    if "/video/" in text:
        scene = _lookup_scene(text, gallery_id)
        if not scene:
            raise ScraperError(f"Scene {gallery_id} was not found")
        set_id = scene.get("photoset_id")
        if set_id:
            hit = _lookup_photoset(str(set_id), source)
            if hit:
                return parse_gallery(hit, text)
        return parse_gallery(scene, text)
    hit = _lookup_photoset(gallery_id, source)
    if not hit:
        raise ScraperError(f"Gallery {gallery_id} was not found")
    source_url = text if text.startswith("http") else None
    return parse_gallery(hit, source_url)


def fetch_gallery_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = payload.get("url")
    if url and (GALLERY_PATH_RE.search(str(url))
                or SCENE_PATH_RE.search(str(url))):
        try:
            return fetch_gallery(url)
        except ScraperError:
            pass
    title = payload.get("title") or ""
    if title:
        cleaned = clean_title(str(title))
        results = search_scenes(cleaned, limit=5)
        if results:
            best = pick_best_scene(results, cleaned)
            if best and best.get("url"):
                try:
                    return fetch_gallery(str(best["url"]))
                except ScraperError:
                    pass
    return {}


def _lookup_movie(movie_id: str, source: Optional[str]) -> Optional[Dict[str, Any]]:
    if source and source != "adulttime":
        try:
            hit = movie_by_id(movie_id, source=source)
        except ScraperError:
            hit = None
        if hit:
            return hit
        return movie_by_id(movie_id)
    return movie_by_id(movie_id, source=source)


def fetch_group(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    movie_id = group_id_from(text)
    source = _source_for_url(text) if text.startswith("http") else None
    hit = _lookup_movie(movie_id, source)
    if not hit:
        raise ScraperError(f"Group {movie_id} was not found")
    source_url = text if text.startswith("http") else None
    catalogue = hit.get("_catalogue") or source or "adulttime"
    return parse_group(hit, source_url, catalogue)


def search_scenes(title: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    if not title or not title.strip():
        return []
    try:
        hits = scene_search(title.strip(), limit=limit or 20)
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    return [parse_scene(hit) for hit in hits]


def pick_best_scene(
        scenes: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the closest title match, or ``None`` below the confidence floor."""
    return _pick_best_title(
        scenes, title, normalise=normalize_title, keys=("title",))


def scene_for_title(title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = clean_title(title)
    if not cleaned:
        return None
    best = pick_best_scene(search_scenes(cleaned, limit=limit), cleaned)
    if not best:
        return None
    try:
        return fetch_scene(str(best.get("url") or ""))
    except ScraperError:
        return best


def _rank_performer(hit: Dict[str, Any], name: str) -> tuple:
    exact = normalize_title(str(hit.get("name") or "")) == normalize_title(name)
    available = {_normalised_site(site)
                 for site in hit.get("availableOnSite") or []}
    on_site = bool(available & PUBLIC_DOMAINS)
    return (not exact, not on_site)


def fetch_performer(value: Any) -> Dict[str, Any]:
    text = str(value or "").strip()
    actor_id = performer_id_from(text)
    source = _source_for_url(text) if text.startswith("http") else None
    if source and source != "adulttime":
        try:
            hit = performer_by_id(actor_id, source=source)
        except ScraperError:
            hit = None
        if not hit:
            hit = performer_by_id(actor_id, source="adulttime")
    elif source == "adulttime":
        hit = performer_by_id(actor_id, source="adulttime")
    else:
        hit = performer_by_id(actor_id)
    if not hit:
        raise ScraperError(f"Performer {actor_id} was not found")
    source_url = text if text.startswith("http") else None
    return parse_performer(hit, source_url)


def search_performers(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    if not name or not name.strip():
        return []
    try:
        hits = performer_search(name.strip(), limit=max(limit, 20))
    except ScraperError as exc:
        if exc.status in (404, 429, 503):
            return []
        raise
    hits.sort(key=lambda hit: _rank_performer(hit, name))
    return [parse_performer(hit) for hit in hits[:limit]]


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    cleaned = _clean_text(name)
    if not cleaned:
        return None
    results = search_performers(cleaned, limit=1)
    return results[0] if results else None


# ---------------------------------------------------------------------------
# Stash entry point
# ---------------------------------------------------------------------------


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = clean_title(str(payload.get("name") or payload.get("title") or ""))
        return search_scenes(name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if url and SCENE_PATH_RE.search(str(url)):
            return fetch_scene(url)
        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        return scene_for_title(str(title)) or {}

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        return search_performers(
            str(payload.get("name") or payload.get("title") or ""), limit=20)

    if action == "performerByFragment":
        url = payload.get("url")
        if url and PERFORMER_PATH_RE.search(str(url)):
            return fetch_performer(url)
        return performer_for_name(
            str(payload.get("name") or "")) or {}

    if action == "galleryByURL":
        return fetch_gallery(payload.get("url", ""))

    if action == "galleryByFragment":
        return fetch_gallery_from_fragment(payload)

    if action == "groupByURL":
        return fetch_group(payload.get("url", ""))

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
    best = pick_best_scene(results, query)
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scrape Adult Time network metadata (Stash-compatible fragments)."
        ))
    parser.add_argument("--proxy", help="Proxy URL (overrides environment)")
    parser.add_argument(
        "--stash",
        choices=["sceneByURL", "sceneByName", "sceneByFragment",
                 "sceneByQueryFragment", "performerByURL",
                 "performerByName", "performerByFragment",
                 "galleryByURL", "galleryByFragment", "groupByURL"],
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
    return parser


def _index_entries(_index_url, _timeout, limit, kind):
    """Return the latest scenes from the Algolia catalogue."""
    if kind not in {"scene", "auto", "all"}:
        return []
    entries = []
    for hit in scene_search("", limit=limit or 20):
        title = clean_title(str(hit.get("title") or ""))
        if title:
            entries.append({"url": _scene_url(hit), "title": title})
    return entries


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(
        argv, __file__, entries_provider=_index_entries)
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
    """Return the Stash JSON shape for a scraper result."""
    return _normalise_stash_result(value)


if __name__ == "__main__":
    sys.exit(main())

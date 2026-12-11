#!/usr/bin/env python3
"""Scrape scene and performer metadata from the AnalVids family.

Supported sites: ``analvids.com``, ``pissvids.com`` and ``bustyworld.com``.
They share the same server-rendered video template and model pages, and the
analvids.com autocomplete endpoint searches all three.

Two ways to use it:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

The script defines both ``sceneByFragment`` and ``sceneByQueryFragment``.
Stash's ``scrapeSingleScene`` only consults ``sceneByQueryFragment`` even
though ``listScrapers`` reports either one as ``FRAGMENT``; defining both
keeps the query dialog and the Scrape Orchestrator working.

Proxy support follows the environment Stash runs in: ``ANALVIDS_PROXY`` (or
``--proxy``) overrides, then the standard ``HTTPS_PROXY``/``HTTP_PROXY``/
``ALL_PROXY`` variables (upper or lower case).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Optional, Tuple

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli

try:
    from lxml import html as lxml_html
except ImportError:  # pragma: no cover - dependency install path
    from xscrape_common.deps import ensure_requirements

    ensure_requirements("lxml")
    from lxml import html as lxml_html

SEARCH_BASE = "https://www.analvids.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "ANALVIDS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30

SITE_HOSTS = ("analvids.com", "pissvids.com", "bustyworld.com")
SCENE_PATH_RE = re.compile(
    r"^https?://(?:www\.)?(?P<host>analvids|pissvids|bustyworld)\.com/"
    r"watch/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?",
    re.IGNORECASE,
)
MODEL_PATH_RE = re.compile(
    r"^https?://(?:www\.)?(?P<host>analvids|pissvids|bustyworld)\.com/"
    r"model/(?P<id>\d+)(?:/(?P<slug>[^/?#]+))?",
    re.IGNORECASE,
)
EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
SITE_SUFFIX_RE = re.compile(
    r"(?:[\s\-–—|_.]+)(?:anal\s*vids|piss\s*vids|busty\s*porn\s*world|"
    r"busty\s*world|legal\s*porno)\s*$",
    re.IGNORECASE,
)
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
RESOLUTION_RE = re.compile(r"(?i)\b(?:2160p?|1080p?|720p?|480p?|360p?|4k|uhd)\b")
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-–—_.|:]+|[\s\-–—_.|:]+$")

# A trailing production code such as GP3561, DTW3235 or "Dtw 3128". The word
# list keeps ordinary title endings ("Part 12", "Anal 18") out.
CODE_SUFFIX_RE = re.compile(
    r"(?:^|[\s_.\-])([A-Za-z]{2,4})\s*(\d{2,4})\s*$")
CODE_BAD_WORDS = {
    "anal", "ass", "bbc", "cum", "deep", "disc", "dvd", "ep", "epi",
    "episode", "fuck", "gape", "gapes", "hard", "hd", "milf", "part",
    "porn", "scene", "sex", "teen", "vol", "xxx",
}

FIXED_STUDIOS = {
    "bustyworld.com": "DDF Busty",
}

GENDER_MAP = {
    "female": "Female",
    "male": "Male",
    "shemale": "Transgender Female",
    "trans": "Transgender Female",
    "transgender": "Transgender Female",
    "transsexual": "Transgender Female",
}


class ScraperError(RuntimeError):
    """Raised when the site cannot be read or returns unexpected data."""


_proxy_override: Optional[str] = None


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _proxy_override

    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()

    return None


def _headers(accept: str) -> Dict[str, str]:
    return {
        "User-Agent": USER_AGENT,
        "Accept": accept,
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": f"{SEARCH_BASE}/",
    }


def _curl_text(url: str, proxy: str) -> str:
    cmd = [
        "curl", "-fsSL", "--compressed", "--max-time", str(TIMEOUT),
        "--proxy", proxy,
        "-A", USER_AGENT,
        "-H", "Accept-Language: en-US,en;q=0.9",
        "-H", f"Referer: {SEARCH_BASE}/",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "ANALVIDS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")
    return proc.stdout


def _urllib_text(url: str, proxy: Optional[str], accept: str) -> str:
    request = urllib.request.Request(url, headers=_headers(accept))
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
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set ANALVIDS_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is "
            "blocked in your region."
        ) from exc
    return body.decode("utf-8", "replace")


def _bypass_proxy(url: str) -> bool:
    """Return True when NO_PROXY/no_proxy matches the URL's host."""
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _transient_error(exc: ScraperError) -> bool:
    text = str(exc).casefold()
    return any(marker in text for marker in (
        "http 429", "http 500", "http 502", "http 503", "http 504",
        "returned error: 503", "timed out", "timeout",
        "temporary failure", "connection reset", "tls connect error",
    ))


def http_text(url: str, proxy: Optional[str] = None,
              accept: str = "text/html,application/xhtml+xml") -> str:
    """GET *url* as text, using the configured proxy when present."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None

    def fetch_once() -> str:
        if proxy:
            if shutil.which("curl"):
                return _curl_text(url, proxy)
            if proxy.lower().startswith("socks"):
                raise ScraperError(
                    "curl is required for SOCKS proxies; install curl or "
                    "unset the proxy environment variables"
                )
            return _urllib_text(url, proxy, accept)
        return _urllib_text(url, None, accept)

    last = None
    for attempt in range(3):
        try:
            return fetch_once()
        except ScraperError as exc:
            last = exc
            if attempt >= 2 or not _transient_error(exc):
                raise
            time.sleep(1.5 * (attempt + 1))
    raise last  # pragma: no cover - loop always returns or raises


def http_json(url: str, proxy: Optional[str] = None) -> Any:
    body = http_text(url, proxy, accept="application/json")
    try:
        return json.loads(body)
    except json.JSONDecodeError as exc:
        raise ScraperError(f"Invalid JSON from {url}") from exc


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def _text(nodes: Iterable[Any]) -> str:
    text = " ".join(" ".join(str(node) for node in nodes).split())
    return re.sub(r"\s+([,.;:!?])", r"\1", text)


def _absolute(base: str, value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    return urllib.parse.urljoin(base, value)


def _site_host(value: str) -> str:
    host = (urllib.parse.urlsplit(value).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _canonical(tree: Any, fallback: str) -> str:
    values = tree.xpath('//link[@rel="canonical"]/@href')
    return str(values[0]).strip() if values else fallback


def extract_code(value: str) -> Optional[str]:
    """Return a trailing production code from a title, if there is one."""
    match = CODE_SUFFIX_RE.search(value or "")
    if not match:
        return None
    word = match.group(1).casefold()
    if word in CODE_BAD_WORDS:
        return None
    return (match.group(1) + match.group(2)).upper()


def split_title_code(value: str) -> Tuple[str, Optional[str]]:
    """Split a trailing production code from a title."""
    code = extract_code(value)
    if not code:
        return value.strip(), None
    match = CODE_SUFFIX_RE.search(value)
    assert match is not None
    return value[:match.start(1)].rstrip(" -–—_.:"), code


def clean_title(value: str) -> str:
    """Strip extensions, resolution tokens and site branding from a title."""
    text = EXTENSION_RE.sub("", str(value or ""))
    text = text.replace("_", " ").replace(".", " ")
    text = SITE_SUFFIX_RE.sub("", text)
    text = RESOLUTION_RE.sub(" ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def scene_id_from(value: Any) -> Optional[str]:
    match = SCENE_PATH_RE.search(str(value or "").strip())
    return match.group("id") if match else None


def model_id_from(value: Any) -> Optional[str]:
    match = MODEL_PATH_RE.search(str(value or "").strip())
    return match.group("id") if match else None


def parse_page(text: str) -> Any:
    try:
        return lxml_html.fromstring(text)
    except Exception as exc:  # lxml raises ParserError and ValueError
        raise ScraperError(f"Could not parse HTML: {exc}") from exc


def fetch_scene_page(value: str) -> Tuple[Any, str]:
    url = str(value or "").strip()
    if not SCENE_PATH_RE.search(url):
        raise ScraperError(f"Not an AnalVids-family scene URL: {url}")
    tree = parse_page(http_text(url))
    return tree, _canonical(tree, url)


def fetch_model_page(value: str) -> Tuple[Any, str]:
    url = str(value or "").strip()
    if not MODEL_PATH_RE.search(url):
        raise ScraperError(f"Not an AnalVids-family model URL: {url}")
    tree = parse_page(http_text(url))
    return tree, _canonical(tree, url)


def _row_value(tree: Any, label: str) -> Optional[str]:
    wanted = label.casefold().rstrip(":")
    for row in tree.xpath('//table[contains(@class,"model__info")]//tr'):
        cells = row.xpath("./td")
        if len(cells) < 2:
            continue
        name = _text(cells[0].itertext()).casefold().rstrip(":")
        if name == wanted:
            return _text(cells[1].itertext()) or None
    return None


def performer_fragment_from_page(tree: Any, page_url: str) -> Dict[str, Any]:
    names = tree.xpath('//h1[contains(@class,"model__title")]/text()')
    if not names:
        names = tree.xpath('//h1/text()')
    name = _text(names)
    if not name:
        raise ScraperError("Performer page has no name")

    country = _row_value(tree, "Nationality")
    aliases = _row_value(tree, "Also known as") or _row_value(tree, "Aliases")

    gender = None
    for href in tree.xpath('//a[contains(@href,"/models/sex/")]/@href'):
        match = re.search(r"/models/sex/([^/]+)/", str(href), re.IGNORECASE)
        if match:
            gender = GENDER_MAP.get(match.group(1).casefold())

    images = tree.xpath(
        '//div[contains(@class,"model__left")]//img/@src') or tree.xpath(
        '//img[contains(@class,"model__photo")]/@src')
    image = _absolute(page_url, images[0]) if images else None

    fragment: Dict[str, Any] = {
        "name": name,
        "urls": [page_url],
    }
    if gender:
        fragment["gender"] = gender
    if country:
        fragment["country"] = country
    if aliases:
        fragment["aliases"] = aliases
    if image:
        fragment["image"] = image
    return fragment


def scene_fragment_from_page(tree: Any, page_url: str) -> Dict[str, Any]:
    headings = tree.xpath('//h1[contains(@class,"watch__title")]')
    if not headings:
        raise ScraperError("Scene page has no title")
    heading = headings[0]

    performers = []
    seen = set()
    for anchor in heading.xpath('.//a[contains(@href,"/model/")]'):
        name = _text(anchor.itertext())
        url = _absolute(page_url, anchor.get("href") or "")
        key = (name.casefold(), url)
        if name and key not in seen:
            seen.add(key)
            performers.append({"name": name, "urls": [url]})

    title_nodes = heading.xpath(
        './/text()[not(ancestor::span[contains(@class,"watch__featuring_models")])]')
    raw_title = _text(title_nodes)
    title, code = split_title_code(raw_title)

    dates = tree.xpath('//i[contains(@class,"bi-calendar3")]/text()')
    date = None
    for value in dates:
        match = re.search(r"\d{4}-\d{2}-\d{2}", value)
        if match:
            date = match.group(0)
            break

    studios = tree.xpath(
        '//div[contains(@class,"genres-list")]'
        '//a[contains(@href,"/studios/")]')
    studio = _text(studios[0].itertext()) if studios else None
    if not studio:
        studio = FIXED_STUDIOS.get(_site_host(page_url))

    tags = [
        _text(anchor.itertext())
        for anchor in tree.xpath(
            '//div[contains(@class,"genres-list") and '
            'contains(@class,"text-primary")]//a')
    ]
    tags = [tag for tag in tags if tag]

    posters = tree.xpath('//video/@data-poster')
    image = _absolute(page_url, posters[0]) if posters else None

    details = _text(tree.xpath(
        '//div[contains(@class,"text-mob-more")]'
        '//text()[not(ancestor::span[contains(@class,"dots")])]'))
    if details and details.casefold() == title.casefold():
        details = ""

    fragment: Dict[str, Any] = {
        "title": title,
        "urls": [page_url],
    }
    if code:
        fragment["code"] = code
    if date:
        fragment["date"] = date
    if details:
        fragment["details"] = details
    if studio:
        fragment["studio"] = {"name": studio}
    if performers:
        fragment["performers"] = performers
    if tags:
        fragment["tags"] = _normalise_tag_list(tags)
    if image:
        fragment["image"] = image
    return fragment


def scene_fragment(url: str) -> Dict[str, Any]:
    tree, canonical = fetch_scene_page(url)
    return scene_fragment_from_page(tree, canonical)


def performer_fragment(url: str) -> Dict[str, Any]:
    tree, canonical = fetch_model_page(url)
    return performer_fragment_from_page(tree, canonical)


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def search_terms(query: str) -> List[Dict[str, Any]]:
    query = " ".join(str(query or "").split())
    if not query:
        return []
    params = urllib.parse.urlencode({"q": query})
    data = http_json(f"{SEARCH_BASE}/api/autocomplete/search?{params}")
    terms = data.get("terms") if isinstance(data, dict) else None
    if not isinstance(terms, list):
        return []
    return [term for term in terms if isinstance(term, dict)]


def search_scenes(query: str, limit: int = 20) -> List[Dict[str, Any]]:
    scenes = []
    seen = set()
    for term in search_terms(query):
        if str(term.get("type") or "").casefold() != "scene":
            continue
        url = str(term.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        scenes.append(term)
        if len(scenes) >= limit:
            break
    return scenes


def search_models(name: str, limit: int = 20) -> List[Dict[str, Any]]:
    models = []
    seen = set()
    for term in search_terms(name):
        if str(term.get("type") or "").casefold() != "model":
            continue
        url = str(term.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        models.append(term)
        if len(models) >= limit:
            break
    return models


def title_similarity(candidate: str, title: str) -> float:
    left = normalize_title(candidate)
    right = normalize_title(title)
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _rounds(terms: Iterable[Dict[str, Any]], title: str,
            code: Optional[str]) -> List[Tuple[float, Dict[str, Any]]]:
    scored = []
    for term in terms:
        name = str(term.get("name") or "")
        score = title_similarity(name, title)
        if code and extract_code(name) == code:
            score = max(score, 0.99)
        scored.append((score, term))
    return sorted(scored, key=lambda item: item[0], reverse=True)


def pick_best(terms: Iterable[Dict[str, Any]], title: str,
              code: Optional[str] = None) -> Optional[Dict[str, Any]]:
    scored = _rounds(terms, title, code)
    if not scored:
        return None
    best_score, best = scored[0]
    if best_score < 0.62:
        return None
    if (len(scored) > 1 and scored[1][0] >= 0.62
            and abs(best_score - scored[1][0]) < 0.02
            and not (code and extract_code(str(best.get("name") or "")) == code)):
        return None
    return best


def title_query_variants(title: str) -> List[str]:
    """Progressively shorter, punctuation-free search queries."""
    base = clean_title(title)
    words = re.sub(r"[^\w\s]+", " ", base, flags=re.UNICODE).split()
    candidates = [base, " ".join(words)]
    for size in (12, 10, 8, 6, 4):
        if len(words) > size:
            candidates.append(" ".join(words[:size]))
    seen, result = set(), []
    for query in candidates:
        key = query.casefold()
        if query and key not in seen:
            seen.add(key)
            result.append(query)
    return result


def scene_for_title(title: str) -> Optional[Dict[str, Any]]:
    """Search by title (and trailing code) and return the best scene."""
    cleaned = clean_title(title)
    if not cleaned:
        return None
    code = extract_code(cleaned)

    queries: List[str] = []
    if code:
        queries.append(code)
    queries += title_query_variants(cleaned)

    for query in queries:
        best = pick_best(search_scenes(query), cleaned, code)
        if not best:
            continue
        try:
            return scene_fragment(str(best.get("url") or ""))
        except ScraperError:
            continue
    return None


def scene_for_filename(value: Any) -> Optional[Dict[str, Any]]:
    text = str(value or "").strip()
    if not text:
        return None
    return scene_for_title(os.path.basename(text))


def performer_for_name(name: str) -> Optional[Dict[str, Any]]:
    models = search_models(name)
    if not models:
        return None
    wanted = normalize_title(name)
    exact = [
        model for model in models
        if normalize_title(str(model.get("name") or "")) == wanted
    ]
    best = exact[0] if exact else pick_best(models, name)
    if not best:
        return None
    try:
        return performer_fragment(str(best.get("url") or ""))
    except ScraperError:
        return None


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _minimal_scene(term: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "title": str(term.get("name") or ""),
        "urls": [str(term.get("url") or "")],
    }


def _minimal_performer(term: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "name": str(term.get("name") or ""),
        "urls": [str(term.get("url") or "")],
    }


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return scene_fragment(str(payload.get("url") or ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        results = []
        for term in search_scenes(name):
            try:
                results.append(scene_fragment(str(term.get("url") or "")))
            except ScraperError:
                results.append(_minimal_scene(term))
            if len(results) >= 5:
                break
        return results

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        url = payload.get("url")
        if isinstance(url, str) and SCENE_PATH_RE.search(url):
            return scene_fragment(url)

        urls = payload.get("urls")
        if isinstance(urls, list):
            for candidate in urls:
                if isinstance(candidate, str) and SCENE_PATH_RE.search(candidate):
                    return scene_fragment(candidate)

        title = payload.get("title") or ""
        if not title:
            files = payload.get("files")
            if isinstance(files, list) and files and isinstance(files[0], dict):
                title = os.path.basename(str(files[0].get("path") or ""))
        return scene_for_filename(title) or {}

    if action == "performerByURL":
        return performer_fragment(str(payload.get("url") or ""))

    if action == "performerByName":
        name = str(payload.get("name") or "")
        results = []
        for term in search_models(name):
            results.append(_minimal_performer(term))
            if len(results) >= 20:
                break
        return results

    if action == "performerByFragment":
        url = payload.get("url")
        if isinstance(url, str) and MODEL_PATH_RE.search(url):
            return performer_fragment(url)

        urls = payload.get("urls")
        if isinstance(urls, list):
            for candidate in urls:
                if isinstance(candidate, str) and MODEL_PATH_RE.search(candidate):
                    return performer_fragment(candidate)

        name = payload.get("name") or ""
        return performer_for_name(str(name)) or {}

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    print(json.dumps(scene_fragment(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    query = clean_title(args.title) or args.title
    results = search_scenes(query, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    best = pick_best(results, query, extract_code(query))
    rows = []
    for term in results:
        rows.append({
            "scene_id": term.get("source_id"),
            "title": term.get("name"),
            "url": term.get("url"),
            "best_match": term is best,
        })
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    print(json.dumps(performer_fragment(args.target), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    models = search_models(args.name, limit=args.limit)
    if not models:
        print("No matches.", file=sys.stderr)
        return 1
    rows = [
        {
            "model_id": model.get("source_id"),
            "name": model.get("name"),
            "url": model.get("url"),
        }
        for model in models
    ]
    print(json.dumps(rows, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc

    out = sys.stdout if args.out in (None, "-") else open(
        args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            try:
                fragment = scene_fragment(target)
            except ScraperError as exc:
                failed += 1
                print(f"skip {target}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()

    print(f"wrote {ok} scene(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape AnalVids/PissVids/BustyWorld metadata "
                    "(Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: ANALVIDS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
            "performerByURL",
            "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title or code")
    search.add_argument("title")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment for a URL")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("name")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


def _stash_result(value: Any) -> Any:
    """Recursively normalise tag names in the fragment sent to Stash."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url" and "urls" not in value:
                if item not in (None, "", []):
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


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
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
            except Exception as exc:  # keep Stash batches alive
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
    except BrokenPipeError:  # e.g. piped into head
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

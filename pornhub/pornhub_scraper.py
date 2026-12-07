import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

# Stash injects the community helper directory for community scrapers. Local
# packages live under me/, so add the shared community helpers explicitly.
_here = Path(__file__).resolve()
for _base in (_here.parent, _here.parents[1], _here.parents[2]):
    _community = _base / "community"
    if (_community / "py_common").is_dir():
        sys.path.insert(0, str(_community))
        break

from py_common import log
from py_common.deps import ensure_requirements
from py_common.types import ScrapedPerformer, ScrapedScene
from py_common.util import scraper_args

ensure_requirements("requests", "lxml")
import lxml.html  # noqa: E402
import requests  # noqa: E402

session = requests.Session()
session.headers.update(
    {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like"
            " Gecko) Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9",
    }
)
session.cookies.set("accessAgeDisclaimerPH", "1", domain=".pornhub.com")


def get_token() -> str | None:
    try:
        result = session.get("https://www.pornhub.com", timeout=15)
    except requests.RequestException as e:
        log.error(f"Failed to fetch Pornhub token page: {e}")
        return None
    # regex extract
    data_token = re.search(r'data-token="([^"]+)"', result.text)
    return data_token.group(1) if data_token else None


def performer_by_name(name: str) -> list[ScrapedPerformer]:
    token = get_token()
    if not token:
        log.warning("Failed to retrieve token for performer search")
        return []

    try:
        response = session.get(
            "https://www.pornhub.com/api/v1/video/search_autocomplete",
            params={
                "q": name,
                "token": token,
                "pornstars": "true",
                "alt": 0,  # hardcoded
            },
            timeout=15,
        )
        data = response.json()
    # JSON decoding errors are ValueErrors
    except (requests.RequestException, ValueError) as e:
        log.warning(f"Failed to fetch or parse Pornhub performer autocomplete: {e}")
        return []

    results: list[ScrapedPerformer] = []
    for model in data.get("models", []):
        results.append(
            {
                "name": model.get("name"),
                "urls": [f"https://www.pornhub.com/model/{model.get('slug')}"],
            }
        )
    for pornstar in data.get("pornstars", []):
        results.append(
            {
                "name": pornstar.get("name"),
                "urls": [f"https://www.pornhub.com/pornstar/{pornstar.get('slug')}"],
            }
        )
    # sort by alphabetical
    results.sort(key=lambda x: x["name"].lower())
    return results


_LEADING_ID_RE = re.compile(r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)")
_TRAILING_RES_RE = re.compile(
    r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b)+\s*$")
_TRAILING_SITE_RE = re.compile(
    r"(?i)\s*[-–—]\s*(?:www\.)?[a-z0-9-]+\.(?:com|net|org|xxx)\s*$")
_LEADING_STUDIO_RE = re.compile(
    r"(?i)^\s*(?:pornpros|biempire|teenfidelity|21naturals|realitykings|mofos|"
    r"brazzers|bangbros|teamskeet|nubiles|fakehub|adulttime|kink)\s*[-:]\s*")


def _punctuation_clean(text: str) -> str:
    cleaned = re.sub(r"[\W_]+", " ", text)
    return " ".join(cleaned.split())


def clean_search_query(name: str) -> str:
    text = re.sub(r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$", "", name)
    text = _LEADING_ID_RE.sub("", text)
    text = _TRAILING_SITE_RE.sub("", text)
    text = re.sub(r"(?i)\s*[-–—]\s*xxx\s+videos?\s*$", "", text)
    text = _TRAILING_RES_RE.sub("", text)
    text = _LEADING_STUDIO_RE.sub("", text)
    return _punctuation_clean(text)


def search_query_variants(name: str) -> list[str]:
    """Try the useful tokens first, then progressively remove filename noise."""
    text = re.sub(r"(?i)\.(?:mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$", "", name)
    no_id = _LEADING_ID_RE.sub("", text)
    no_hard_noise = _TRAILING_RES_RE.sub("", _TRAILING_SITE_RE.sub("", no_id))
    no_studio = _LEADING_STUDIO_RE.sub("", no_hard_noise)
    variants = [
        _punctuation_clean(text),
        _punctuation_clean(no_id),
        _punctuation_clean(no_hard_noise),
        _punctuation_clean(no_studio),
        clean_search_query(name),
    ]
    seen = set()
    result = []
    for variant in variants:
        if variant and variant not in seen:
            seen.add(variant)
            result.append(variant)
    return result


def parse_scene_search_results(html_content: str) -> list[ScrapedScene]:
    # lxml only fails to parse an empty document
    if not html_content or not html_content.strip():
        return []

    tree = lxml.html.fromstring(html_content)
    results: list[ScrapedScene] = []

    # Match search video list items excluding bottom recommendations
    items = tree.xpath(
        '//ul[contains(@class, "search-video-thumbs") and not(@id="bottomVideos")]/li[contains(@class, "pcVideoListItem") or contains(@class, "videoBox")]'
    )
    if not items:
        items = tree.xpath(
            '//ul[contains(@class, "search-video-thumbs") and not(@id="bottomVideos")]/li'
        )

    for item in items:
        # Title & URL
        title_nodes = item.xpath(
            './/div[contains(@class, "thumbnail-info-wrapper")]//span[@class="title"]/a'
        )
        if not title_nodes:
            title_nodes = item.xpath(
                './/span[contains(@class, "title")]/a | .//a[contains(@class, "linkVideoThumb")]'
            )
        if not title_nodes:
            continue

        title_el = title_nodes[0]
        href = title_el.get("href", "")
        if not href or "viewkey=" not in href:
            continue

        video_url = f"https://www.pornhub.com{href}" if href.startswith("/") else href
        title = title_el.get("title") or title_el.text_content().strip()
        if not title:
            continue

        # Image
        image_nodes = item.xpath('.//div[contains(@class, "phimage")]//img')
        image_url = None
        if image_nodes:
            img = image_nodes[0]
            image_url = (
                img.get("data-mediumthumb")
                or img.get("data-thumb_url")
                or img.get("data-image")
                or img.get("src")
            )
            if image_url and image_url.startswith("//"):
                image_url = f"https:{image_url}"

        # Studio / Channel / Model
        studio_nodes = item.xpath(
            './/div[contains(@class, "thumbnail-info-wrapper")]//div[contains(@class, "usernameWrap")]/a'
        )
        studio_name = None
        if studio_nodes:
            studio_href = studio_nodes[0].get("href", "")
            if re.search(r"/(channels|model|pornstar)/", studio_href):
                studio_name = studio_nodes[0].text_content().strip()

        scene_res: ScrapedScene = {
            "title": title,
            "urls": [video_url],
        }
        if image_url:
            scene_res["image"] = image_url
        if studio_name:
            scene_res["studio"] = {"name": studio_name}

        results.append(scene_res)

    return results


def _search_once(query: str) -> list[ScrapedScene]:
    log.info(f"Searching Pornhub for scenes with query: {query!r}")
    try:
        response = session.get(
            "https://www.pornhub.com/video/search",
            params={"search": query},
            timeout=15,
        )
    except requests.RequestException as e:
        log.error(f"Failed to query Pornhub search: {e}")
        return []

    if response.status_code in (403, 404):
        # Pornhub returns 404 when a search has no results.
        return []
    if response.status_code != 200:
        log.warning(f"Pornhub search returned status code {response.status_code}")
        return []

    parsed_url = urlparse(response.url)
    if parsed_url.path in ("", "/"):
        log.warning(f"Pornhub search was redirected to homepage: {response.url}")
        return []

    return parse_scene_search_results(response.text)


def scene_by_name(name: str) -> list[ScrapedScene]:
    clean_name = clean_search_query(name)
    if not clean_name or not any(character.isalpha() for character in clean_name):
        # Numeric-only names are usually other sites' ids; a Pornhub text
        # search cannot resolve them.
        return []

    log.info(f"Searching Pornhub for {name!r}")
    for query in search_query_variants(name):
        results = _search_once(query)
        if results:
            return results
    return []


def fragment_title(args: dict) -> str:
    title = str(args.get("title") or args.get("name") or "").strip()
    if title:
        return title
    files = args.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        return os.path.basename(str(files[0].get("path") or ""))
    return ""


def main():
    op, args = scraper_args()
    result = None
    match op, args:
        case "performer-by-name", {"name": name} if name:
            result = performer_by_name(name)
        case "scene-by-name", {"name": name} if name:
            result = scene_by_name(name)
        case "scene-by-query-fragment", args:
            title = fragment_title(args)
            results = scene_by_name(title) if title else []
            result = results[0] if results else {}
        case _:
            log.error(f"Operation: {op}, arguments: {json.dumps(args)}")
            sys.exit(1)

    print(json.dumps(result))


if __name__ == "__main__":
    main()

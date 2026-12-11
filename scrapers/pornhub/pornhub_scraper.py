import argparse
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

_shared = _here.parents[1] / "_xscrape_shared"
if _shared.is_dir() and str(_shared) not in sys.path:
    sys.path.insert(0, str(_shared))

from xscrape_common.tags import (
    dedupe_names,
    normalise_tag_list as _normalise_tag_list,
    normalise_tag_name,
)
from xscrape_common.index import run_index_cli

# The index CLI only needs the stdlib shared helper. Handle it before py_common
# and the Stash-only dependencies are imported so the script also runs from a
# plain shell without the community helper tree.
if __name__ == "__main__":
    _index_result = run_index_cli(None, __file__)
    if _index_result is not None:
        raise SystemExit(_index_result)

from py_common import log
from py_common.deps import ensure_requirements
from py_common.types import ScrapedPerformer, ScrapedScene, ScrapedStudio

ensure_requirements("requests", "lxml")
import lxml.html  # noqa: E402
import requests  # noqa: E402

try:  # Optional TLS-impersonation fallback, matching yt-dlp's PornhubIE.
    from curl_cffi import requests as _curl_cffi_requests
except ImportError:  # pragma: no cover - depends on the runtime environment
    _curl_cffi_requests = None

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


def _impersonated_get(url: str, *, params=None, timeout: int = 15):
    """Fetch a Pornhub page with curl_cffi, or return None when unavailable."""
    if _curl_cffi_requests is None:
        log.warning(
            "Pornhub requested browser impersonation but curl_cffi is not "
            "installed; install it with 'python3 -m pip install curl_cffi'")
        return None
    try:
        return _curl_cffi_requests.get(
            url,
            params=params,
            impersonate="chrome",
            timeout=timeout,
            headers={"Accept-Language": "en-US,en;q=0.9"},
            cookies={"accessAgeDisclaimerPH": "1"},
        )
    except Exception as e:  # curl_cffi raises its own request exceptions
        log.warning(f"Pornhub impersonated fetch failed for {url}: {e}")
        return None


def _get_with_retry(url: str, *, params=None, timeout: int = 15):
    """GET a page, retrying blocked requests with browser impersonation."""
    response = None
    try:
        response = session.get(url, params=params, timeout=timeout)
    except requests.RequestException as e:
        log.warning(f"Failed to fetch Pornhub page {url}: {e}")
    if response is not None and response.status_code not in (403, 429):
        return response

    status = response.status_code if response is not None else "no response"
    log.warning(
        f"Pornhub page {url} returned {status}; retrying with browser "
        "impersonation")
    retry = _impersonated_get(url, params=params, timeout=timeout)
    return retry if retry is not None else response


def get_token() -> str | None:
    result = _get_with_retry("https://www.pornhub.com", timeout=15)
    if result is None or result.status_code != 200:
        if result is not None:
            log.error(
                f"Failed to fetch Pornhub token page: status "
                f"{result.status_code}")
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
        response = _get_with_retry(
            "https://www.pornhub.com/api/v1/video/search_autocomplete",
            params={
                "q": name,
                "token": token,
                "pornstars": "true",
                "alt": 0,  # hardcoded
            },
            timeout=15,
        )
        if response is None:
            log.warning("Failed to fetch Pornhub performer autocomplete")
            return []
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
    r"brazzers|bangbros|teamskeet|nubiles|fakehub|adulttime|kink)"
    r"(?:\s*[-:]\s*|\s+)")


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
    response = _get_with_retry(
        "https://www.pornhub.com/video/search",
        params={"search": query},
        timeout=15,
    )
    if response is None:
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


def _text(node) -> str:
    return " ".join(node.text_content().split()) if node is not None else ""


def _absolute(url: str | None) -> str | None:
    if not url:
        return None
    if url.startswith("//"):
        return f"https:{url}"
    if url.startswith("/"):
        return f"https://www.pornhub.com{url}"
    return url


def _first_content(tree, xpath: str) -> str | None:
    for value in tree.xpath(xpath):
        if hasattr(value, "text_content"):
            text = _text(value)
        else:
            text = str(value or "").strip()
        if text:
            return text
    return None


def parse_scene_page(html_content: str, url: str) -> ScrapedScene:
    """Parse a full Pornhub watch page for the fragment actions.

    ``sceneByQueryFragment`` runs as a script, but the detail-rich parsing lives
    in the XPath ``sceneByURL`` definition. Without this parser Stash's
    ``scrapeSingleScene`` returns the search hit only, so performers and tags
    were missing when the orchestrator scraped by title/URL.
    """
    if not html_content or not html_content.strip():
        return {}

    tree = lxml.html.fromstring(html_content)

    title = _first_content(tree, '//meta[@property="og:title"]/@content')
    if not title:
        title = _first_content(tree, "//h1")
    if not title:
        return {}

    canonical = _first_content(tree, '//meta[@property="og:url"]/@content') or url
    detail_xpath = "//div[contains(@class,'video-detailed-info')]"
    video_details = tree.xpath(detail_xpath)
    detail = video_details[0] if video_details else None

    tags: list[str] = []
    performers: list[ScrapedPerformer] = []
    studio: ScrapedStudio | None = None

    if detail is not None:
        tags.extend(
            _text(node) for node in detail.xpath(
                ".//a[@data-label='category' or @data-label='tag']")
        )
        for node in detail.xpath(".//a[@data-label='pornstar']"):
            name = _text(node)
            if not name:
                continue
            performer: ScrapedPerformer = {"name": name}
            href = _absolute(node.get("href"))
            if href:
                performer["urls"] = [href]
            performers.append(performer)

        channel = _first_content(
            detail, ".//a[@data-label='channel']/@href")
        studio_name = _first_content(
            detail, ".//a[@data-label='channel']")
        if studio_name:
            studio = {"name": studio_name}
            channel_url = _absolute(channel)
            if channel_url:
                studio["url"] = channel_url

    # Affiliate channels expose the studio through the action bar instead.
    studio_badge = tree.xpath(
        "//div[contains(@class,'video-actions-tabs')]"
        "//span[not(ancestor::div[@class='from'])][contains(concat(' '"
        ",normalize-space(@class),' '),' usernameBadgesWrapper ')]//a"
    )
    if studio_badge:
        name = _text(studio_badge[0])
        if name and not studio:
            studio = {"name": name}
            href = _absolute(studio_badge[0].get("href"))
            if href:
                studio["url"] = href
        if name and not any(
                (performer.get("name") or "").casefold() == name.casefold()
                for performer in performers):
            performer = {"name": name}
            href = _absolute(studio_badge[0].get("href"))
            if href:
                performer["urls"] = [href]
            performers.append(performer)

    scene: ScrapedScene = {"title": title}
    if canonical:
        scene["urls"] = [canonical]
        match = re.search(r"[?&]viewkey=([^&#]+)", canonical)
        if match:
            scene["code"] = match.group(1)

    image = _first_content(tree, '//meta[@property="og:image"]/@content')
    if image:
        scene["image"] = image

    date = re.search(
        r"'video_date_published'\s*:\s*'(\d{8})'", html_content)
    if date:
        raw = date.group(1)
        scene["date"] = f"{raw[:4]}-{raw[4:6]}-{raw[6:]}"

    duration = re.search(
        r'"duration"\s*:\s*"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"',
        html_content)
    if duration:
        hours, minutes, seconds = (
            int(part or 0) for part in duration.groups())
        total = hours * 3600 + minutes * 60 + seconds
        if total:
            scene["duration"] = total

    tag_names = dedupe_names(
        [normalise_tag_name(name) for name in tags])
    if tag_names:
        scene["tags"] = [{"name": name} for name in tag_names]
    if performers:
        scene["performers"] = performers
    if studio:
        scene["studio"] = studio
    return scene


def _info_piece(tree, label: str) -> str | None:
    for piece in tree.xpath(
            "//div[contains(@class,'infoPiece')]"
            "[.//span[contains(., $label)]]", label=label):
        value = _first_content(piece, ".//span[contains(@class,'smallInfo')]")
        if value:
            return value
        text = _text(piece)
        if ":" in text:
            value = text.split(":", 1)[1].strip()
            if value:
                return value
    return None


def _parse_date(value: str | None) -> str | None:
    if not value:
        return None
    text = value.strip()
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
    if match:
        return match.group(0)
    match = re.search(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})", text)
    if match:
        months = {
            "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
            "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
        }
        month = months.get(match.group(1)[:3].lower())
        if month:
            return f"{int(match.group(3)):04d}-{month:02d}-{int(match.group(2)):02d}"
    return None


def _year(value: str | None) -> str | None:
    if not value:
        return None
    match = re.search(r"\d{4}", value)
    return match.group(0) if match else None


def parse_performer_page(html_content: str, url: str) -> ScrapedPerformer:
    """Parse a Pornhub model/pornstar page."""
    if not html_content or not html_content.strip():
        return {}

    tree = lxml.html.fromstring(html_content)
    name = _first_content(
        tree, '//h1[@itemprop="name"] | //div[@class="infoContainer"]//h1')
    if not name:
        return {}

    performer: ScrapedPerformer = {"name": name}

    birthdate = _parse_date(
        _first_content(tree, '//span[@itemprop="birthDate"]')
        or _info_piece(tree, "Born:"))
    if birthdate:
        performer["birthdate"] = birthdate

    country = _info_piece(tree, "Birthplace:") or _info_piece(
        tree, "City and Country:") or _info_piece(tree, "Birth Place:")
    if country:
        country = re.sub(r".+,\s?([^,]+$)", r"\1", country).strip()
        if country in ("US", "United States of America"):
            country = "USA"
        if country:
            performer["country"] = country

    gender = _info_piece(tree, "Gender:")
    if gender:
        gender_map = {
            "Trans Man": "transgender_male",
            "Trans Woman": "transgender_female",
        }
        if gender in gender_map:
            performer["gender"] = gender_map[gender]

    measurements = _info_piece(tree, "Measurements:")
    if measurements:
        performer["measurements"] = measurements

    weight = _info_piece(tree, "Weight:")
    if weight:
        match = re.search(r"\((\d+)\s*kg\)", weight)
        if match:
            performer["weight"] = match.group(1)

    height = _info_piece(tree, "Height:")
    if height:
        match = re.search(r"\((\d+)\s*cm\)", height)
        if match:
            performer["height"] = match.group(1)

    details = _first_content(
        tree,
        '//div[@itemprop="description" or starts-with(@class,"text longBio")]')
    if details:
        performer["details"] = details

    for field, label in (
            ("ethnicity", "Ethnicity:"),
            ("fake_tits", "Fake Boobs:"),
            ("piercings", "Piercings:"),
            ("tattoos", "Tattoos:"),
            ("hair_color", "Hair Color:")):
        value = _info_piece(tree, label)
        if value:
            performer[field] = value

    career = _info_piece(tree, "Career Start and End:")
    if career:
        years = re.findall(r"\d{4}", career)
        if years:
            performer["career_start"] = years[0]
            if len(years) > 1:
                performer["career_end"] = years[-1]

    urls: list[str] = []
    canonical = _first_content(tree, '//link[@rel="canonical"][1]/@href')
    if canonical:
        urls.append(canonical)
    for href in tree.xpath(
            '//ul[contains(@class,"socialList")]'
            '//a[contains(@href,"instagram.com/")]/@href'
            '| //ul[contains(@class,"socialList")]'
            '//a[contains(@href,"twitter.com/")]/@href'):
        absolute = _absolute(href)
        if absolute and absolute not in urls:
            urls.append(absolute)
    if urls:
        performer["urls"] = urls

    image = _first_content(
        tree, '//div[@class="thumbImage"]/img/@src'
        '| //img[@id="getAvatar"]/@src')
    if image:
        performer["image"] = _absolute(image)

    return _stash_result(performer)


def performer_by_url(url: str) -> ScrapedPerformer:
    try:
        response = session.get(url, timeout=20)
    except requests.RequestException as e:
        log.warning(f"Failed to fetch Pornhub performer {url}: {e}")
        return {}
    if response.status_code != 200:
        log.warning(
            f"Pornhub performer {url} returned status {response.status_code}; "
            "retrying with browser impersonation")
        response = _impersonated_get(url, timeout=20)
    if response is None or response.status_code != 200:
        return {}
    return parse_performer_page(response.text, response.url or url)


def _is_scene_page(status_code: int, final_url: str | None) -> bool:
    # Pornhub redirects blocked or removed videos to the homepage with a 200
    # status. Parsing that page yields no performers/tags (and often no title),
    # so treat it as a failed fetch rather than a valid scene.
    return status_code == 200 and bool(
        re.search(r"view_video\.php|/video/", final_url or ""))


def _fetch_scene_page(url: str) -> tuple[str, str] | None:
    try:
        response = session.get(url, timeout=20)
    except requests.RequestException as e:
        log.warning(f"Failed to fetch Pornhub scene {url}: {e}")
    else:
        if _is_scene_page(response.status_code, response.url):
            return response.text, response.url or url
        if response.status_code == 404:
            log.warning(f"Pornhub scene {url} returned status code 404")
            return None
        log.warning(
            f"Pornhub scene {url} returned status {response.status_code} "
            f"at {response.url}; retrying with browser impersonation")

    # yt-dlp's PornhubIE now impersonates a browser for key requests because
    # the site redirects some plain HTTP clients to the homepage. Mirror that
    # here so fragment scraping can still reach the detail page.
    if _curl_cffi_requests is None:
        log.warning(
            "Pornhub requested browser impersonation but curl_cffi is not "
            "installed; install it with 'python3 -m pip install curl_cffi'")
        return None
    try:
        response = _curl_cffi_requests.get(
            url,
            impersonate="chrome",
            timeout=20,
            headers={"Accept-Language": "en-US,en;q=0.9"},
            cookies={"accessAgeDisclaimerPH": "1"},
        )
    except Exception as e:  # curl_cffi raises its own request exceptions
        log.warning(f"Pornhub impersonated fetch failed for {url}: {e}")
        return None
    if not _is_scene_page(response.status_code, response.url):
        log.warning(
            f"Pornhub scene {url} impersonated fetch returned status "
            f"{response.status_code} at {response.url}")
        return None
    return response.text, response.url or url


def scene_by_url(url: str) -> ScrapedScene:
    short = re.search(r"/shorties/([A-Za-z0-9]+)", url or "")
    if short:
        url = f"https://www.pornhub.com/view_video.php?viewkey={short.group(1)}"
    page = _fetch_scene_page(url)
    if not page:
        return {}
    html_content, final_url = page
    return parse_scene_page(html_content, final_url)


def fragment_title(args: dict) -> str:
    title = str(args.get("title") or args.get("name") or "").strip()
    if title:
        return title
    files = args.get("files")
    if isinstance(files, list) and files and isinstance(files[0], dict):
        return os.path.basename(str(files[0].get("path") or ""))
    return ""


def fragment_url(args: dict) -> str | None:
    for key in ("url", "urls"):
        value = args.get(key)
        if isinstance(value, list) and value:
            value = value[0]
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def fragment_scene(args: dict) -> ScrapedScene:
    """Return full metadata for a fragment, fetching the scene page if possible."""
    url = fragment_url(args)
    if url and re.search(r"view_video\.php\?viewkey=", url):
        return scene_by_url(url)

    title = fragment_title(args)
    results = scene_by_name(title) if title else []
    if not results:
        return {}
    best = results[0]
    target = (best.get("urls") or [None])[0]
    if target:
        scene = scene_by_url(target)
        if scene:
            return scene
        log.warning(
            f"Falling back to the Pornhub search hit for {target}: "
            "scene page did not return detail metadata")
    return best


STASH_ACTIONS = (
    "sceneByURL",
    "sceneByFragment",
    "sceneByQueryFragment",
    "sceneByName",
    "performerByURL",
    "performerByName",
)


def stash_action(action: str, payload: dict):
    match action, payload:
        case "sceneByURL", {"url": url} if url:
            return scene_by_url(url)
        case "sceneByFragment" | "sceneByQueryFragment", payload:
            return fragment_scene(payload)
        case "performerByURL", {"url": url} if url:
            return performer_by_url(url)
        case "performerByName", {"name": name} if name:
            return performer_by_name(name)
        case "sceneByName", {"name": name} if name:
            return scene_by_name(name)
        case _:
            log.error(f"Operation: {action}, arguments: {json.dumps(payload)}")
            return None


def main(argv=None):
    _index_result = run_index_cli(argv, __file__)
    if _index_result is not None:
        return _index_result
    parser = argparse.ArgumentParser(
        description="Scrape Pornhub metadata for Stash script scrapers."
    )
    parser.add_argument(
        "--stash",
        required=True,
        choices=STASH_ACTIONS,
        help="Stash operation to run; reads a JSON fragment on stdin",
    )
    args = parser.parse_args(argv)

    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        log.error(f"Invalid Stash input JSON: {e}")
        return 1
    if not isinstance(payload, dict):
        log.error("Stash input must be a JSON object")
        return 1

    result = stash_action(args.stash, payload)
    if result is None:
        return 1

    print(json.dumps(_stash_result(result)))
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

# SPDX-License-Identifier: AGPL-3.0-or-later
"""Aylo catalogue-API client for the xscrape Aylo family.

This is an xscrape-owned rewrite of the community ``AyloAPI`` helper.  It keeps
the same API surface the site packages rely on, but has no dependency on that
package or on ``py_common``: token discovery, the per-domain token cache, URL
construction, API parsing, search and fragment handling all live here.

The token cache defaults to ``.state/aylo_tokens.json`` beside this module and
can be moved with ``XSCRAPE_AYLO_TOKEN_FILE``.  Settings and proxy overrides are
environment variables; see ``README.md``.
"""

from __future__ import annotations

import contextlib
import datetime
import difflib
import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Optional
from urllib.parse import urlparse

import aylo_http as _http
import aylo_bangusa as _bangusa
try:
    from xscrape_common.titles import title_match_score
except ImportError:  # direct aylo_api imports in package tests
    def title_match_score(candidate: Any, wanted: Any) -> float:
        return _matcher(str(wanted or ""), str(candidate or ""))

from aylo_util import (
    clean_details,
    dig,
    guess_country,
    normalise_search_query,
    slugify,
)

try:  # pragma: no cover - repository targets Linux
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

API_HOST = "https://site-api.project1service.com"
RELEASES_API = API_HOST + "/v2/releases"
ACTORS_API = API_HOST + "/v1/actors"

# StashDB rejects image uploads over this.
MAX_IMAGE_BYTES = 10 * 1024 * 1024

TOKEN_FILE_ENV = "XSCRAPE_AYLO_TOKEN_FILE"
TOKEN_LOCK_NAME = ".aylo_tokens.lock"


def default_postprocess(obj: Any, _api: Any) -> Any:
    return obj


## Token cache


def token_file() -> Path:
    configured = os.environ.get(TOKEN_FILE_ENV)
    if configured and configured.strip():
        return Path(configured.strip()).expanduser()
    return Path(__file__).resolve().parent / ".state" / "aylo_tokens.json"


def _read_tokens(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        str(domain): entry
        for domain, entry in data.items()
        if isinstance(entry, dict)
    }


def _write_tokens(path: Path, tokens: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    ordered = dict(sorted(tokens.items(), key=lambda item: item[0]))
    temporary = path.with_name(".{}.{}.tmp".format(path.name, os.getpid()))
    try:
        with open(temporary, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(ordered, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(temporary)


@contextlib.contextmanager
def _token_lock(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = path.parent / TOKEN_LOCK_NAME
    handle = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_UN)
        os.close(handle)


def all_domains() -> List[str]:
    """Return the domains with a cached instance token."""
    return list(_read_tokens(token_file()).keys())


def _today() -> str:
    return datetime.date.today().isoformat()


def get_token_for(domain: str,
                  fallback: Callable[[str], Optional[str]]) -> Optional[str]:
    """Return a valid instance token, refreshing it through *fallback*."""
    path = token_file()
    today = _today()

    tokens = _read_tokens(path)
    entry = tokens.get(domain)
    if (isinstance(entry, dict) and entry.get("date") == today
            and entry.get("token")):
        return str(entry["token"])

    token = fallback("https://www.{}.com".format(domain))
    if not token:
        return None

    with _token_lock(path):
        # Merge with the on-disk cache so a concurrent scrape does not lose
        # tokens for other domains.
        current = _read_tokens(path)
        current[domain] = {"token": token, "date": today}
        _write_tokens(path, current)
    return token


def site_name(url: str) -> str:
    """Return the Aylo brand label of *url*, e.g. ``brazzers``."""
    return urlparse(url).netloc.split(".")[-2]


## HTTP


def _fetch_instance_token(url: str,
                          site_key: Optional[str] = None) -> Optional[str]:
    try:
        response = _http.request(
            "GET", url,
            site_key=site_key or site_name(url),
            impersonate_on_block=True,
        )
    except Exception as exc:
        _http.error("failed to fetch {} for an instance token: {}".format(
            url, exc))
        return None

    token = None
    try:
        token = response.cookies.get("instance_token")
    except Exception:
        token = None
    if not token:
        match = re.search(r'"jwt":"(eyJ[^"]+)"', getattr(response, "text", ""))
        token = match.group(1) if match else None
    if not token:
        _http.error(
            "failed to get instance_token from '{}': is this site in the "
            "Aylo network?".format(url))
    return token


def _create_headers_for(domain: str,
                        site_key: Optional[str] = None) -> Dict[str, str]:
    token = get_token_for(
        domain,
        fallback=lambda url: _fetch_instance_token(url, site_key=site_key),
    )
    if token is None:
        _http.error("unable to get an API token for '{}'".format(domain))
        return {}
    origin = "https://{}".format(domain)
    return {
        "Instance": token,
        "User-Agent": _http.user_agent(),
        "Origin": origin,
        "Referer": origin,
    }


def _api_request(url: str, headers: Dict[str, str],
                 site_key: Optional[str] = None) -> Any:
    try:
        response = _http.request("GET", url, headers=headers, site_key=site_key)
    except Exception as exc:
        _http.error("request to {} failed: {}".format(url, exc))
        return None

    if response.status_code == 429:
        _http.error(
            "429 Too Many Requests from the Aylo API; slow down or use a "
            "different proxy")
        return None

    try:
        api_response = response.json()
    except ValueError as exc:
        _http.error("Aylo API returned invalid JSON: {}".format(exc))
        return None

    # Validation errors and provider misses come wrapped in a dict.
    if isinstance(api_response, dict) and "result" not in api_response:
        code = api_response.get("code")
        message = str(api_response.get("message") or "").strip()
        is_miss = code == 2000 or (
            isinstance(code, int) and 1000 <= code < 2000)
        if is_miss:
            detail = message or "provider miss"
            errors = api_response.get("errors") or []
            if isinstance(errors, list) and errors:
                bits = []
                for error in errors:
                    if isinstance(error, dict):
                        bits.append(str(
                            error.get("message") or error.get("code") or error))
                    else:
                        bits.append(str(error))
                detail += " (" + "; ".join(bits) + ")"
            _http.info("Aylo API miss for {}: code {} {}".format(
                url, code, detail))
            return None
        api_response = [api_response]
    if isinstance(api_response, list):
        details = "\n- ".join(
            json.dumps(item, indent=None) for item in api_response)
        _http.error("errors from the Aylo API:\n- {}".format(details))
        return None

    if _http.debug_enabled():
        try:
            with open("api_response.json", "w", encoding="utf-8") as handle:
                json.dump(api_response, handle, indent=2)
        except OSError as exc:
            _http.debug("could not save api_response.json: {}".format(exc))

    return api_response.get("result")


## API result conversion


def _parse_date(value: Any) -> Optional[str]:
    if not value:
        return None
    for pattern in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ",
                    "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(str(value), pattern).strftime(
                "%Y-%m-%d")
        except ValueError:
            continue
    return None


def _construct_url(api_result: Dict[str, Any]) -> Optional[str]:
    brand = api_result.get("brand")
    # Brands without their own public site.
    if not brand or brand in ("leviproductions",):
        return None
    type_ = api_result.get("type")
    id_ = api_result.get("id")
    title = api_result.get("title")
    if not type_ or not id_ or not title:
        return None
    return "https://www.{}.com/{}/{}/{}".format(
        brand, type_, id_, slugify(title))


def _construct_performer_url(api_result: Dict[str, Any], site: str) -> str:
    return "https://www.{}.com/model/{}/{}".format(
        site, api_result.get("id"), slugify(api_result.get("name")))


def get_studio(api_object: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    studio_name = (dig(api_object, "collections", 0, "name") or "").strip()
    parent_name = (
        dig(api_object, "brandMeta", ("displayName", "name", "shortName"))
        or ""
    ).strip()
    if studio_name:
        if parent_name and parent_name.lower() != studio_name.lower():
            return {"name": studio_name, "parent": {"name": parent_name}}
        return {"name": studio_name}
    if parent_name:
        return {"name": parent_name}
    _http.error("no studio for {} with id {}".format(
        api_object.get("type"), api_object.get("id")))
    return None


# As documented by AdultSun, these tag IDs appear neutral but are actually
# gendered, so map them to their gender-specific counterparts.
TAGS_MAP = {
    90: "Athletic Woman",
    107: "White Woman",
    112: "Black Woman",
    113: "European Woman",
    121: "Latina Woman",
    125: "Black Hair (Female)",
    126: "Blond Hair (Female)",
    127: "Brown Hair (Female)",
    128: "Red Hair (Female)",
    215: "Rimming Him",
    274: "Rimming Her",
    374: "Black Man",
    376: "European Man",
    377: "Latino Man",
    378: "White Man",
    379: "Black Hair (Male)",
    380: "Blond Hair (Male)",
    381: "Brown Hair (Male)",
    383: "Red Hair (Male)",
    385: "Shaved Head",
    386: "Short Hair (Male)",
}


def to_tag(api_object: Dict[str, Any]) -> Dict[str, Any]:
    tag_id = api_object.get("id")
    name = str(api_object.get("name") or "").strip()
    return {"name": TAGS_MAP.get(tag_id, name)}


def to_tags(api_object: Dict[str, Any]) -> List[Dict[str, Any]]:
    tags = api_object.get("tags") or []
    return [
        to_tag(tag) for tag in tags
        if isinstance(tag, dict)
        and ("name" in tag or tag.get("id") in TAGS_MAP)
    ]


def to_marker(api_object: Dict[str, Any]) -> Dict[str, Any]:
    return {**to_tag(api_object), "seconds": api_object["startTime"]}


def to_scraped_performer(
    performer_from_api: Dict[str, Any],
    site: Optional[str] = None,
) -> Dict[str, Any]:
    brand = dig(performer_from_api, "brand")
    if brand and brand not in ("actorsandtags", "phpactors"):
        _http.error(
            "attempted to scrape a '{}' (ID: {}) as a performer".format(
                performer_from_api.get("type", "mystery"),
                performer_from_api.get("id", "unknown"),
            ))
        raise ValueError("invalid performer from API")

    performer: Dict[str, Any] = {
        "name": performer_from_api.get("name", ""),
        "gender": performer_from_api.get("gender", ""),
    }

    aliases = ", ".join(
        alias for alias in performer_from_api.get("aliases") or []
        if alias.lower() != performer["name"].lower()
    )
    if aliases:
        performer["aliases"] = aliases

    if details := performer_from_api.get("bio"):
        performer["details"] = details

    # All remaining fields are only available when scraped directly.

    # Aylo sometimes returns unreasonably small heights.
    height = performer_from_api.get("height")
    if height and height > 5:
        performer["height"] = str(round(height * 2.54))

    if weight := performer_from_api.get("weight"):
        performer["weight"] = str(round(weight / 2.205))

    if birthdate := _parse_date(performer_from_api.get("birthday")):
        performer["birthdate"] = birthdate

    if birthplace := performer_from_api.get("birthPlace"):
        performer["country"] = guess_country(birthplace)

    if measurements := performer_from_api.get("measurements"):
        performer["measurements"] = measurements

    images = dig(performer_from_api, "images", "master_profile") or {}
    if images:
        urls = [
            image
            for alternative in images.values()
            if (image := dig(alternative, ("xx", "xl", "lg", "md", "sm"), "url"))
        ]
        if urls:
            performer["images"] = urls

    if tags := to_tags(performer_from_api):
        performer["tags"] = tags

    if site:
        performer["urls"] = [_construct_performer_url(performer_from_api, site)]

    return performer


def full_size(image: str, site_key: Optional[str] = None) -> str:
    """Return the original image unless it exceeds StashDB's upload limit."""
    original = re.sub(r"/m=[^/]+", "", image)
    if not _http.limit_image_size():
        return original
    response = _http.head(
        original, allow_redirects=True, site_key=site_key,
        timeout_seconds=_http.timeout())
    if response is None:
        return original
    try:
        size = int(response.headers.get("content-length", 0))
    except (TypeError, ValueError):
        return original
    if size > MAX_IMAGE_BYTES:
        _http.debug("original image is {:.1f} MiB, using the resized one".format(
            size / 2**20))
        return image
    return original


def to_scraped_group(group_from_api: Dict[str, Any],
                     site_key: Optional[str] = None) -> Dict[str, Any]:
    if group_from_api.get("type") not in ("movie", "serie"):
        _http.error("attempted to scrape a '{}' (ID: {}) as a group".format(
            group_from_api.get("type"), group_from_api.get("id")))
        raise ValueError("invalid group from API")

    group: Dict[str, Any] = {"name": group_from_api.get("title", "")}

    if url := _construct_url(group_from_api):
        group["urls"] = [url]

    if synopsis := dig(group_from_api, "description"):
        group["synopsis"] = synopsis

    front_image = (
        dig(group_from_api, "images", "cover", 0, "xx", "url")
        or dig(group_from_api, "images", "poster", 0, "xx", "url")
    )
    if front_image:
        group["front_image"] = full_size(front_image, site_key=site_key)

    if date := _parse_date(dig(group_from_api, "dateReleased")):
        group["date"] = date

    if studio := get_studio(group_from_api):
        group["studio"] = studio

    return group


def to_scraped_scene(scene_from_api: Dict[str, Any],
                     site_key: Optional[str] = None) -> Dict[str, Any]:
    if scene_from_api.get("type") != "scene":
        _http.error("attempted to scrape a '{}' (ID: {}) as a scene".format(
            scene_from_api.get("type"), scene_from_api.get("id")))
        raise ValueError("invalid scene from API")

    scene: Dict[str, Any] = {
        "title": scene_from_api.get("title", ""),
        "code": str(scene_from_api.get("id", "")),
        "performers": [
            to_scraped_performer(performer, dig(scene_from_api, "brand"))
            for performer in scene_from_api.get("actors") or []
        ],
        "tags": to_tags(scene_from_api),
    }

    if date := _parse_date(scene_from_api.get("dateReleased")):
        scene["date"] = date

    if url := _construct_url(scene_from_api):
        scene["urls"] = [url]

    details = dig(scene_from_api, "description") or dig(
        scene_from_api, "parent", "description")
    if details:
        scene["details"] = clean_details(details)

    image = dig(
        scene_from_api,
        "images",
        ("poster", "poster_fallback"),
        0,
        ("xx", "xl", "lg", "md", "sm", "xs"),
        "url",
    )
    if image:
        scene["image"] = full_size(image, site_key=site_key)

    length = dig(scene_from_api, "videos", "mediabook", "length")
    if length and length >= 10:
        scene["duration"] = length

    if dig(scene_from_api, "parent", "type") in ("movie", "serie"):
        scene["groups"] = [to_scraped_group(
            scene_from_api["parent"], site_key=site_key)]

    if studio := get_studio(scene_from_api):
        scene["studio"] = studio

    if _http.scrape_markers() and (markers := scene_from_api.get("timeTags")):
        scene["markers"] = [to_marker(marker) for marker in markers]

    return scene


def to_scraped_gallery(scraped_scene: Dict[str, Any]) -> Dict[str, Any]:
    gallery: Dict[str, Any] = {}
    for key in ("title", "code", "details", "urls", "date", "studio", "tags",
                "performers"):
        value = scraped_scene.get(key)
        if value:
            gallery[key] = value
    return gallery


## Scene markers


def _format_time(seconds: int) -> str:
    if seconds > 3600:
        return "{}:{:02}:{:02}".format(
            seconds // 3600, (seconds // 60) % 60, seconds % 60)
    return "{}:{:02}".format((seconds // 60) % 60, seconds % 60)


def add_markers(scene_id: str, markers: List[Dict[str, Any]]) -> None:
    """Add scene markers, skipping tags Stash does not know about."""
    raw_tags = _http.graphql(
        "query allTags { allTags { name id aliases } }")
    if not raw_tags:
        _http.error("failed to get tags from Stash")
        return

    tags = {tag["name"].lower(): tag["id"] for tag in raw_tags["allTags"]}
    tags.update({
        alias.lower(): tag["id"]
        for tag in raw_tags["allTags"]
        for alias in tag["aliases"]
    })

    existing = _http.graphql(
        "query FindScene($id: ID!){ findScene(id: $id) "
        "{ scene_markers { title seconds } } }",
        {"id": scene_id},
    )
    if not existing:
        _http.error("failed to get existing markers from Stash")
        return
    existing_markers = existing["findScene"]["scene_markers"]

    valid = [marker for marker in markers
             if str(marker.get("name", "")).lower() in tags]
    invalid = [marker for marker in markers
               if str(marker.get("name", "")).lower() not in tags]
    if invalid:
        names = ", ".join({str(marker.get("name")) for marker in invalid})
        _http.debug("skipping {} markers, tags do not exist: {}".format(
            len(invalid), names))

    _http.debug("adding {} out of {} markers to scene {}".format(
        len(valid), len(markers), scene_id))
    create_query = (
        "mutation SceneMarkerCreate($input: SceneMarkerCreateInput!) "
        "{ sceneMarkerCreate(input: $input) { id } }"
    )
    for marker in sorted(valid, key=lambda item: item["seconds"]):
        name = marker["name"]
        seconds = marker["seconds"]
        if any(existing_marker["seconds"] == seconds
               for existing_marker in existing_markers):
            _http.debug("skipping marker '{}' at {} because it already exists"
                        .format(name, _format_time(seconds)))
            continue
        _http.graphql(create_query, {
            "input": {
                "title": name,
                "primary_tag_id": tags[name.lower()],
                "seconds": int(seconds),
                "scene_id": scene_id,
                "tag_ids": [],
            },
        })
        _http.debug("added marker '{}' at {}".format(
            name, _format_time(seconds)))


## URL scraping


def _id_from_url(url: str, kind: str) -> Optional[str]:
    match = re.search(r"/(\d+)/", url or "")
    if not match:
        _http.error(
            "can't get the ID of the {}. Is this URL from an Aylo site?"
            .format(kind))
        return None
    return match.group(1)


def scene_from_url(
    url: str,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if _bangusa.is_bangusa_url(url):
        scene = _bangusa.scene_from_url(url, site_key=site_key)
        if scene is None:
            return None
        return postprocess(scene, {})
    scene_id = _id_from_url(url, "scene")
    if not scene_id:
        return None
    _http.debug("scene ID: {}".format(scene_id))

    domain = site_name(url)
    headers = _create_headers_for(domain, site_key=site_key)
    if not headers:
        return None
    api_scene = _api_request(
        "{}/{}".format(RELEASES_API, scene_id), headers, site_key=site_key)
    if not api_scene:
        return None

    # A trailer still carries the correct scene data in its parent.
    if (dig(api_scene, "type") != "scene"
            and dig(api_scene, "parent", "type") == "scene"):
        _http.debug("result is a trailer, using parent scene data")
        api_scene = api_scene["parent"]

    return postprocess(
        to_scraped_scene(api_scene, site_key=site_key), api_scene)


def gallery_from_url(
    url: str,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Scrape a gallery, treating the Aylo scene as one (they share URLs)."""
    scene = scene_from_url(url, postprocess=postprocess, site_key=site_key)
    if not scene:
        return None
    return to_scraped_gallery(scene)


def performer_from_url(
    url: str,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if _bangusa.is_bangusa_url(url):
        performer = _bangusa.performer_from_url(url, site_key=site_key)
        if performer is None:
            return None
        return postprocess(performer, {})
    performer_id = _id_from_url(url, "performer")
    if not performer_id:
        return None
    _http.debug("performer ID: {}".format(performer_id))

    domain = site_name(url)
    headers = _create_headers_for(domain, site_key=site_key)
    if not headers:
        return None
    api_performer = _api_request(
        "{}/{}".format(ACTORS_API, performer_id), headers, site_key=site_key)
    if not api_performer:
        return None
    return postprocess(
        to_scraped_performer(api_performer, site=domain), api_performer)


def movie_from_url(
    url: str,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    group_id = _id_from_url(url, "group")
    if not group_id:
        return None
    _http.debug("group ID: {}".format(group_id))

    domain = site_name(url)
    headers = _create_headers_for(domain, site_key=site_key)
    if not headers:
        return None
    api_group = _api_request(
        "{}/{}".format(RELEASES_API, group_id), headers, site_key=site_key)
    if not api_group:
        return None

    if dig(api_group, "type") in ("movie", "serie"):
        return postprocess(
            to_scraped_group(api_group, site_key=site_key), api_group)

    if dig(api_group, "parent", "type") in ("movie", "serie"):
        _http.debug("result is a scene or trailer, using parent group data")
        parent_id = api_group["parent"]["id"]
        return movie_from_url(
            url.replace("/{}/".format(group_id), "/{}/".format(parent_id)),
            postprocess=postprocess, site_key=site_key)

    _http.error("release {} is not part of a movie or series".format(group_id))
    return None


## Search


def _matcher(query: str, candidate: str) -> float:
    return round(
        difflib.SequenceMatcher(
            None, query.lower(), str(candidate or "").lower()).ratio(),
        3,
    )


def _search_domains(search_domains: Optional[Iterable[str]]) -> List[str]:
    if search_domains:
        return list(dict.fromkeys(search_domains))
    _http.warning("searching every known Aylo domain; this can be slow")
    return all_domains()


def find_scene(
    query: str,
    search_domains: Optional[Iterable[str]] = None,
    min_ratio: Optional[float] = None,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return the first scene whose title exceeds the similarity threshold."""
    if not query:
        _http.error("no scene query provided")
        return None
    query = normalise_search_query(query)
    threshold = _http.minimum_similarity() if min_ratio is None else min_ratio
    domains = _search_domains(search_domains)
    _http.debug("matching '{}' against {} sites".format(query, len(domains)))

    for domain in domains:
        _http.debug("searching '{}'".format(domain))
        headers = _create_headers_for(domain, site_key=site_key)
        if not headers:
            continue
        api_response = _api_request(
            "{}/v2/releases?search={}&type=scene".format(
                API_HOST, _quote(query)),
            headers, site_key=site_key,
        )
        if not api_response:
            continue
        best = max(api_response, key=lambda item: _matcher(
            query, item.get("title", "")))
        ratio = _matcher(query, best.get("title", ""))
        if ratio >= threshold:
            _http.info(
                "found scene '{}' with {:.2%} similarity on '{}'".format(
                    best.get("title"), ratio, domain))
            return postprocess(
                to_scraped_scene(best, site_key=site_key), best)
        _http.info("giving up on '{}': best result '{}' at {:.2%} similarity"
                   .format(domain, best.get("title"), ratio))

    _http.info("no scenes found for '{}'".format(query))
    return None


def find_performer(
    query: str,
    search_domains: Optional[Iterable[str]] = None,
    min_ratio: Optional[float] = None,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return the first performer whose name exceeds the similarity threshold."""
    if not query:
        _http.error("no performer query provided")
        return None
    threshold = _http.minimum_similarity() if min_ratio is None else min_ratio
    domains = _search_domains(search_domains)
    _http.debug("matching '{}' against {} sites".format(query, len(domains)))

    for domain in domains:
        _http.debug("searching '{}'".format(domain))
        headers = _create_headers_for(domain, site_key=site_key)
        if not headers:
            continue
        api_response = _api_request(
            "{}/v1/actors?search={}".format(API_HOST, _quote(query)),
            headers, site_key=site_key,
        )
        if not api_response:
            continue
        best = max(api_response, key=lambda item: _matcher(
            query, item.get("name", "")))
        ratio = _matcher(query, best.get("name", ""))
        if ratio >= threshold:
            _http.info(
                "found performer '{}' with {:.2%} similarity on '{}'".format(
                    best.get("name"), ratio, domain))
            return postprocess(
                to_scraped_performer(best, domain), best)
        _http.info("giving up on '{}': best result '{}' at {:.2%} similarity"
                   .format(domain, best.get("name"), ratio))

    _http.info("no performers found for '{}'".format(query))
    return None


def scene_search(
    query: str,
    search_domains: Optional[Iterable[str]] = None,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return up to ten scenes ordered by title similarity."""
    if not query:
        _http.error("no scene query provided")
        return []
    query = normalise_search_query(query)
    domains = _search_domains(search_domains)
    _http.debug("searching for '{}' on {} sites".format(query, len(domains)))

    results: List[Dict[str, Any]] = []
    seen = set()
    search_url = "{}/v2/releases?search={}&type=scene&limit=10".format(
        API_HOST, _quote(query))

    for domain in domains:
        _http.debug("searching '{}'".format(domain))
        headers = _create_headers_for(domain, site_key=site_key)
        if not headers:
            continue
        api_response = _api_request(search_url, headers, site_key=site_key)
        if not api_response:
            continue

        candidates = [
            postprocess(to_scraped_scene(result, site_key=site_key), result)
            for result in api_response
            if str(result.get("id")) not in seen
            and result.get("type") == "scene"
        ]
        results.extend(
            candidate for candidate in candidates
            if _matcher(query, candidate.get("title", "")) > 0.5
            and str(candidate.get("code")) not in seen
        )
        seen.update(str(candidate.get("code")) for candidate in candidates)
        if len(results) >= 10:
            _http.warning("found more than ten results, stopping search")
            break

    _http.info("search finished, found {} candidates".format(len(results)))
    return sorted(
        results,
        key=lambda candidate: (
            title_match_score(candidate.get("title", ""), query),
            _matcher(query, candidate.get("title", "")),
        ),
        reverse=True,
    )


def performer_search(
    query: str,
    search_domains: Optional[Iterable[str]] = None,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    site_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return up to ten performers ordered by name similarity."""
    if not query:
        _http.error("no performer query provided")
        return []
    domains = _search_domains(search_domains)
    _http.debug("searching for '{}' on {} sites".format(query, len(domains)))

    results: List[Dict[str, Any]] = []
    seen = set()
    search_url = "{}/v1/actors?search={}&limit=10".format(
        API_HOST, _quote(query))

    for domain in domains:
        _http.debug("searching '{}'".format(domain))
        headers = _create_headers_for(domain, site_key=site_key)
        if not headers:
            continue
        api_response = _api_request(search_url, headers, site_key=site_key)
        if not api_response:
            continue

        candidates = [
            postprocess(to_scraped_performer(result, domain), result)
            for result in api_response
        ]
        results.extend(
            candidate for candidate in candidates
            if _matcher(query, candidate.get("name", "")) > 0.5
            and candidate.get("name") not in seen
        )
        seen.update(candidate.get("name") for candidate in candidates)
        if len(results) >= 10:
            _http.warning("found more than ten results, stopping search")
            break

    _http.debug("search finished, found {} candidates".format(len(results)))
    return sorted(
        results,
        key=lambda candidate: _matcher(query, candidate.get("name", "")),
        reverse=True,
    )


def _quote(value: str) -> str:
    from urllib.parse import quote_plus
    return quote_plus(str(value or ""))


## Fragment scraping


def _domain_key(url: str) -> str:
    host = urlparse(str(url or "")).netloc.lower().split(".")
    return host[-2] if len(host) > 1 else ""


def fragment_urls(
    fragment: Dict[str, Any],
    search_domains: Optional[Iterable[str]] = None,
    url_domains: Optional[Iterable[str]] = None,
) -> List[str]:
    """Return the fragment's Aylo URLs, known-token domains first.

    URLs from unrelated metadata sites are ignored so a numeric ID on another
    site cannot be fetched as an Aylo scene.
    """
    wanted = set(url_domains or search_domains or ())
    known = set(all_domains())
    urls = [
        str(url) for url in (fragment.get("urls") or [])
        if _domain_key(str(url)) in wanted or _domain_key(str(url)) in known
    ]
    return sorted(urls, key=lambda url: _domain_key(url) not in known)


def scene_from_fragment(
    fragment: Dict[str, Any],
    search_domains: Optional[Iterable[str]] = None,
    min_ratio: Optional[float] = None,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    url_domains: Optional[Iterable[str]] = None,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Scrape a scene from a fragment's URLs, falling back to its title."""
    _http.debug("fragment scraping scene {}".format(fragment.get("id")))
    tried = False
    for url in fragment_urls(fragment, search_domains, url_domains):
        tried = True
        _http.debug("using scene URL: '{}'".format(url))
        if scene := scene_from_url(url, postprocess=postprocess,
                                   site_key=site_key):
            markers = dig(scene, "markers", default=[])
            if markers:
                if fragment.get("id") and _http.scrape_markers():
                    add_markers(str(fragment["id"]), markers)
                else:
                    _http.debug(
                        "this scene has {} markers; enable AYLO_SCRAPE_MARKERS "
                        "to add them".format(len(markers)))
            return scene
        _http.debug("failed to scrape scene from URL")

    if title := fragment.get("title"):
        tried = True
        _http.debug("searching for '{}'".format(title))
        # Filename fragments have no URL anchor, so be deliberately permissive
        # instead of rejecting weak title matches.
        if scene := find_scene(
            title, search_domains, min_ratio=0.10,
            postprocess=postprocess, site_key=site_key,
        ):
            return scene
        _http.debug("failed to find scene by title")

    _http.debug(
        "cannot scrape from this fragment: no matching scene"
        if tried else "cannot scrape from this fragment: need a title or URL")
    return None


def gallery_from_fragment(
    fragment: Dict[str, Any],
    search_domains: Optional[Iterable[str]] = None,
    min_ratio: Optional[float] = None,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    url_domains: Optional[Iterable[str]] = None,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Scrape a gallery from a fragment's URLs, falling back to its title."""
    _http.debug("fragment scraping gallery {}".format(fragment.get("id")))
    tried = False
    for url in fragment_urls(fragment, search_domains, url_domains):
        tried = True
        _http.debug("using gallery URL: '{}'".format(url))
        if gallery := gallery_from_url(url, postprocess=postprocess,
                                       site_key=site_key):
            return gallery
        _http.debug("failed to scrape gallery from URL")

    if title := fragment.get("title"):
        tried = True
        _http.debug("searching for '{}'".format(title))
        if scene := find_scene(
            title, search_domains, min_ratio=min_ratio,
            postprocess=postprocess, site_key=site_key,
        ):
            return to_scraped_gallery(scene)
        _http.debug("failed to find gallery by title")

    _http.debug(
        "cannot scrape from this fragment: no matching gallery"
        if tried else "cannot scrape from this fragment: need a title or URL")
    return None


def performer_from_fragment(
    fragment: Dict[str, Any],
    search_domains: Optional[Iterable[str]] = None,
    min_ratio: Optional[float] = None,
    postprocess: Callable[[Any, Any], Any] = default_postprocess,
    *,
    url_domains: Optional[Iterable[str]] = None,
    site_key: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Scrape a performer from a fragment's URLs, falling back to its name."""
    _http.debug("fragment scraping performer")
    for url in fragment_urls(fragment, search_domains, url_domains):
        _http.debug("using performer URL: '{}'".format(url))
        if performer := performer_from_url(url, postprocess=postprocess,
                                           site_key=site_key):
            return performer
        _http.debug("failed to scrape performer from URL")

    if name := fragment.get("name"):
        _http.debug("searching for '{}'".format(name))
        return find_performer(
            name, search_domains, min_ratio=min_ratio,
            postprocess=postprocess, site_key=site_key)

    _http.debug("cannot scrape from this fragment: need a URL or name")
    return None

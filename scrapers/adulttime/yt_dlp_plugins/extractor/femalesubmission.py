"""yt-dlp extractor plugin for femalesubmission.com.

Female Submission is a Gamma/Adult Time freetour. Scene metadata (including
the public trailer URLs) lives in the network's Algolia ``all_scenes`` index.
The page embeds the current search key in ``window.env``.

The full scene is members-only, so this extractor exposes the free public
trailer qualities and labels them accordingly.
"""

from __future__ import annotations

import json
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    parse_duration,
    parse_resolution,
    url_or_none,
)

__all__ = ["FemaleSubmissionIE"]

IMAGE_CDN = "https://images03-fame.gammacdn.com"
_ENV_RE = re.compile(r"window\.env\s*=\s*(\{.*?\});", re.S)
_BR_RE = re.compile(r"<\s*/?\s*br\s*/?\s*>", re.I)


def _extract_auth(webpage):
    match = _ENV_RE.search(webpage)
    if match:
        try:
            env = json.loads(match.group(1))
        except ValueError:
            env = {}
        algolia = ((env.get("api") or {}).get("algolia") or {})
        if algolia.get("applicationID") and algolia.get("apiKey"):
            return str(algolia["applicationID"]), str(algolia["apiKey"])
    direct = re.search(
        r'appId\s*:\s*["\']([^"\']+)["\'][^}]*?apiKey\s*:\s*["\']([^"\']+)["\']',
        webpage,
    )
    if direct:
        return direct.group(1), direct.group(2)
    raise ExtractorError(
        "Could not find Algolia credentials on the page", expected=True)


def _clean(value):
    text = _BR_RE.sub("\n", str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _scene_image(hit):
    pictures = hit.get("pictures")
    if not isinstance(pictures, dict):
        return None
    best = None
    for group in ("nsfw", "sfw"):
        top = ((pictures.get(group) or {}).get("top") or {})
        if isinstance(top, dict):
            for value in top.values():
                if value:
                    best = str(value)
    if not best:
        for key in ("1920x1080", "1280x720", "960x544", "485x270"):
            if pictures.get(key):
                best = str(pictures[key])
                break
    if not best:
        return None
    return f"{IMAGE_CDN}/movies{best}" if best.startswith("/") else best


def _format_size(value):
    try:
        size = int(value)
    except (TypeError, ValueError):
        return None
    return size if size > 0 else None


def _trailer_formats(hit):
    formats = []
    seen_urls = set()
    seen_ids = set()

    def add(label, format_url, size=None):
        if not format_url or format_url in seen_urls:
            return
        label = str(label or "trailer")
        format_id = f"trailer-{label}"
        if format_id in seen_ids:
            return
        seen_urls.add(format_url)
        seen_ids.add(format_id)
        fmt = {
            "url": format_url,
            "format_id": format_id,
            "ext": "mp4",
            "format_note": "Free public trailer",
        }
        resolution = parse_resolution(label)
        if resolution:
            fmt.update(resolution)
        filesize = _format_size(size)
        if filesize:
            fmt["filesize"] = filesize
        formats.append(fmt)

    for item in hit.get("video_formats") or []:
        if not isinstance(item, dict):
            continue
        add(item.get("format") or "trailer",
            item.get("trailer_url"), item.get("size"))
    if not formats:
        trailers = hit.get("trailers")
        if isinstance(trailers, dict):
            for label, format_url in trailers.items():
                add(label, format_url)
    formats.sort(key=lambda fmt: (
        fmt.get("height") or 0, fmt.get("format_id") or ""))
    return formats


class FemaleSubmissionIE(InfoExtractor):
    _VALID_URL = (
        r"https?://(?:www\.)?femalesubmission\.com/(?:[a-z]{2}/)?"
        r"video/(?:[^/?#]+/)*(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.femalesubmission.com/en/video/femalesubmission/"
                "Coming-Home/144430"
            ),
            "info_dict": {
                "id": "144430",
                "title": "Coming Home",
                "ext": "mp4",
                "upload_date": "20190129",
                "duration": 2585,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.femalesubmission.com/en/video/144430",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        clip_id = self._match_id(url)
        webpage = self._download_webpage(url, clip_id)
        app_id, api_key = _extract_auth(webpage)

        response = self._download_json(
            f"https://{app_id}-dsn.algolia.net/1/indexes/all_scenes/query",
            clip_id, note="Downloading scene metadata",
            data=json.dumps({
                "query": "",
                "filters": f"clip_id:{clip_id} AND sitename:femalesubmission",
                "hitsPerPage": 1,
                "attributesToHighlight": [],
            }).encode(),
            headers={
                "Content-Type": "application/json",
                "X-Algolia-Application-Id": app_id,
                "X-Algolia-API-Key": api_key,
                "Referer": "https://www.femalesubmission.com/",
                "Origin": "https://www.femalesubmission.com",
            },
        )
        hits = response.get("hits") if isinstance(response, dict) else None
        hit = hits[0] if hits else None
        if not isinstance(hit, dict):
            raise ExtractorError(
                f"Scene {clip_id} was not found in the search index",
                expected=True)

        formats = _trailer_formats(hit)
        if not formats:
            raise ExtractorError(
                "No free public trailer found for this scene", expected=True)

        title = _clean(hit.get("title")) or f"Female Submission {clip_id}"
        description = _clean(hit.get("description")) or None
        if description and description.casefold() == title.casefold():
            description = None

        upload_date = None
        date_match = re.match(
            r"(\d{4})-(\d{2})-(\d{2})", str(hit.get("release_date") or ""))
        if date_match:
            upload_date = "".join(date_match.groups())

        cast = []
        for actor in hit.get("actors") or []:
            if isinstance(actor, dict):
                name = _clean(actor.get("name"))
                if name and name not in cast:
                    cast.append(name)

        tags = []
        for item in hit.get("categories") or []:
            if isinstance(item, dict):
                name = _clean(item.get("name"))
            else:
                name = _clean(item)
            if name and name not in tags:
                tags.append(name)
        for value in hit.get("content_tags") or []:
            name = _clean(value)
            if name and name not in tags:
                tags.append(name)

        duration = hit.get("length")
        if not isinstance(duration, int):
            duration = parse_duration(hit.get("clip_length"))

        studio = _clean(
            (hit.get("mainChannel") or {}).get("name")
            or hit.get("serie_name")
            or hit.get("sitename_pretty"))

        return {
            "id": clip_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": url,
            "thumbnail": url_or_none(_scene_image(hit)),
            "description": description,
            "duration": duration,
            "upload_date": upload_date,
            "cast": cast or None,
            "tags": tags or None,
            "uploader": studio or "Female Submission",
        }

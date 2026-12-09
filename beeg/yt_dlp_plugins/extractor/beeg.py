"""yt-dlp extractor plugin for beeg.com.

This overrides the older built-in Beeg extractor: Beeg moved to the Externulls
fact API and now returns playback descriptors from ``/video/play_url/<id>``
instead of the old ``hls_resources`` map.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/beeg
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/beeg/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    int_or_none,
    traverse_obj,
    unified_timestamp,
    urljoin,
)

__all__ = ["BeegIE"]

API = "https://store.externulls.com"
THUMBS = "https://thumbs.externulls.com"
VIDEO = "https://video.beeg.com"


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _dedupe(values):
    out = []
    seen = set()
    for value in values:
        name = _clean_text(value)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _skip_tag(name):
    if "{" in (name or "") or "}" in (name or ""):
        return True
    return bool(re.match(
        r"^\d+p$|^\d+\s*-\s*\d+\s*min$|^from\s+creator$", name or "", re.I))


class BeegIE(InfoExtractor):
    IE_NAME = "beeg"
    _VALID_URL = r"https?://(?:www\.)?beeg\.com/(?:video/)?-?(?P<id>\d+)"
    _TESTS = [
        {
            "url": "https://beeg.com/1277207756",
            "info_dict": {
                "id": "1277207756",
                "title": "Czech teens licking each other",
                "ext": "mp4",
                "duration": 1114,
                "upload_date": "20240301",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _facts(self, video_id):
        # The site canonicalises some URLs with a leading zero
        # (``beeg.com/-0275526492479294``) but the API parses the id as an
        # integer and rejects it ("invalid integer: invalid syntax").
        api_id = video_id.lstrip("0") or "0"
        return self._download_json(
            f"{API}/facts/file/{api_id}", video_id,
            note="Downloading fact metadata")

    def _formats(self, video_id):
        api_id = video_id.lstrip("0") or "0"
        descriptor = self._download_webpage(
            f"{API}/video/play_url/{api_id}", video_id,
            note="Downloading playback descriptor", fatal=False)
        if descriptor:
            descriptor = descriptor.strip()
            if descriptor.startswith(("/", "key=")):
                hls_url = f"{VIDEO}/{descriptor.lstrip('/')}"
                formats = self._extract_m3u8_formats(
                    hls_url, video_id, "mp4", m3u8_id="hls", fatal=False)
                if formats:
                    return formats

        # Older API fallback: file.hls_resources.
        facts = self._facts(video_id)
        resources = traverse_obj(
            facts, ("file", "hls_resources")) or {}
        formats = []
        for format_id, video_uri in (resources or {}).items():
            if not video_uri:
                continue
            height = int_or_none(self._search_regex(
                r"fl_cdn_(\d+)", format_id, "height", default=None))
            current = self._extract_m3u8_formats(
                f"{VIDEO}/{video_uri}", video_id, ext="mp4",
                m3u8_id=str(height), fatal=False)
            for fmt in current:
                fmt["height"] = height
            formats.extend(current)
        return formats

    def _real_extract(self, url):
        video_id = self._match_id(url)
        facts = self._facts(video_id)
        file_obj = facts.get("file") or {}
        if not file_obj:
            raise ExtractorError("Beeg returned no file data", expected=True)

        title = _clean_text(traverse_obj(
            file_obj, ("data", 0, "cd_value")))
        for item in file_obj.get("data") or []:
            if (isinstance(item, dict)
                    and str(item.get("cd_column") or "").casefold()
                    in {"sf_name", "title"}):
                title = _clean_text(item.get("cd_value")) or title
                break
        if not title:
            title = f"Beeg video {video_id}"

        formats = self._formats(video_id)
        if not formats:
            raise ExtractorError(
                "No playable formats returned by Beeg", expected=True)

        fc_facts = [
            item for item in facts.get("fc_facts") or []
            if isinstance(item, dict)
        ]
        first_fact = min(
            fc_facts, key=lambda item: int(item.get("id") or 0)
        ) if fc_facts else {}

        tags = []
        cast = []
        uploader = None
        for tag in facts.get("tags") or []:
            if not isinstance(tag, dict):
                continue
            name = _clean_text(tag.get("tg_name"))
            if not name:
                continue
            if tag.get("is_owner"):
                if uploader is None:
                    uploader = name
                continue
            if tag.get("is_person"):
                cast.append(name)
                continue
            if not _skip_tag(name):
                tags.append(name)

        thumb_id = (first_fact.get("fc_thumbs") or ["1"])[-1]
        thumbnail_id = video_id.lstrip("0") or "0"
        thumbnail = (
            f"{THUMBS}/videos/{thumbnail_id}/{thumb_id}.jpg?size=1280x720")

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "thumbnail": thumbnail,
            "duration": int_or_none(file_obj.get("fl_duration")),
            "timestamp": unified_timestamp(first_fact.get("fc_created")),
            "description": _clean_text(traverse_obj(
                file_obj, ("data", 0, "cd_value")))
            if traverse_obj(file_obj, ("data", 0, "cd_column")) not in
            (None, "sf_name")
            else None,
            "age_limit": 18,
            "webpage_url": urljoin(url, f"https://beeg.com/{video_id}"),
        }
        if uploader:
            info["uploader"] = uploader
        if cast:
            info["cast"] = _dedupe(cast)
        if tags:
            info["tags"] = _dedupe(tags)
        return {key: value for key, value in info.items()
                if value not in (None, "", [], {})}

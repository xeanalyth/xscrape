"""yt-dlp extractor plugin for myvidster.com.

MyVidster is a bookmarking site.  A bookmark page embeds the source page via
an external player, so this extractor resolves the source chain and returns
the underlying media when it can.  It understands:

* direct ``.mp4`` / ``.m3u8`` URLs in the source page;
* jwplayer/videojs source objects;
* ``/api/stream`` player endpoints that return a ``streaming_url``.

If the source host is unsupported and no media can be found, yt-dlp's normal
URL result handling is used so a dedicated extractor can try the original URL.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/myvidster
    ln -s "$PWD/yt_dlp_plugins" \
        ~/.config/yt-dlp/plugins/myvidster/yt_dlp_plugins
"""

from __future__ import annotations

import html as _html
import json
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError, determine_ext, urljoin

__all__ = ["MyVidsterIE"]


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", _html.unescape(str(value))).strip() or None


def _upload_date(value):
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _ld_graph(webpage):
    objects = []
    for raw in re.findall(
            r"<script\b[^>]*type=[\"']application/ld\+json[\"'][^>]*>"
            r"(.*?)</script>", webpage or "", re.S | re.I):
        try:
            data = json.loads(_html.unescape(raw).strip())
        except (ValueError, TypeError):
            continue
        if isinstance(data, list):
            objects.extend(item for item in data if isinstance(item, dict))
        elif isinstance(data, dict):
            graph = data.get("@graph")
            if isinstance(graph, list):
                objects.extend(item for item in graph if isinstance(item, dict))
            objects.append(data)
    return objects


def _typed(graph, type_name):
    wanted = type_name.casefold()
    return [
        item for item in graph
        if str(item.get("@type", "")).casefold() == wanted
    ]


def _canonical(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage or "", re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = re.search(r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I)
            if href:
                return urljoin(fallback, href.group(1))
    return fallback


def _page_title(webpage, video):
    header = re.search(
        r'<div\s+class="details_header">(.*?)</div>',
        webpage or "", re.S | re.I)
    if header:
        anchors = re.findall(r"<a\b[^>]*>(.*?)</a>", header.group(1),
                             re.S | re.I)
        if anchors:
            title = _clean_text(re.sub(r"<[^>]+>", " ", anchors[-1]))
            if title:
                return title
    title = _clean_text(video.get("name"))
    title = re.sub(r"\s*[-|]\s*MyVidster\s*$", "", title, flags=re.I).strip()
    title = re.sub(
        r"\s+video bookmark\s*[-|]?\s*$", "", title, flags=re.I).strip()
    return title or None


def _tag_names(webpage):
    block = re.search(
        r'<div[^>]*id="video-tags-card"[^>]*>(.*?)</div>\s*</div>',
        webpage or "", re.S | re.I)
    if not block:
        return []
    names = [
        _clean_text(re.sub(r"<[^>]+>", " ", inner))
        for inner in re.findall(
            r'<a\b[^>]*href="[^"]*/tag/[^"]*"[^>]*>(.*?)</a>',
            block.group(1), re.S | re.I)
    ]
    out = []
    seen = set()
    for name in names:
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            out.append(name)
    return out


def _media_from_page(webpage, page_url):
    candidates = []
    for match in re.finditer(
            r"https?://[^\"'\s<>]+?\.(?:mp4|m3u8)(?:\?[^\"'\s<>]*)?",
            webpage or "", re.I):
        value = _html.unescape(match.group(0))
        if value not in candidates:
            candidates.append(value)
    for match in re.finditer(
            r"""["'](?:streaming_url|file|src)["']\s*:\s*
                ["'](https?://[^"']+?\.(?:mp4|m3u8)[^"']*)["']""",
            webpage or "", re.I | re.X):
        value = _html.unescape(match.group(1))
        if value not in candidates:
            candidates.insert(0, value)
    return candidates


def _embed_links(webpage, page_url):
    links = []
    for match in re.finditer(
            r'<iframe\b[^>]*\bsrc\s*=\s*["\']([^"\']+)["\']',
            webpage or "", re.I):
        src = _html.unescape(match.group(1))
        if src.startswith("//"):
            src = urllib.parse.urlsplit(page_url).scheme + ":" + src
        links.append(urljoin(page_url, src))
    for match in re.finditer(
            r'https?://[^"\'<>\s]+/(?:e|v|embed)/[^"\'<>\s]+',
            webpage or "", re.I):
        links.append(_html.unescape(match.group(0)))
    out = []
    seen = set()
    for link in links:
        link = link.strip().rstrip("\\")
        if not link.startswith(("http://", "https://")):
            continue
        if link == page_url or link in seen:
            continue
        seen.add(link)
        out.append(link)
    return out[:8]


class MyVidsterIE(InfoExtractor):
    IE_NAME = "myvidster"
    _VALID_URL = (
        r"https?://(?:www\.)?myvidster\.com/(?:mobile/)?"
        r"(?:video|vsearch)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.myvidster.com/video/798488811/"
                "MateoTomas_Nude_Leaks_Big_Orgies_Gangbangs_And_Group_"
                "Fucks_Slutty_Insatiable_Facials_And_Dick_Sucking_Spermy_"
                "Fills_Handsome_Masculine_DILFs_Love_Fucking_19"
            ),
            "info_dict": {
                "id": "798488811",
                "title": (
                    "MateoTomas Nude Leaks, Big Orgies Gangbangs And Group "
                    "Fucks, Slutty Insatiable Facials And Dick Sucking "
                    "Spermy Fills, Handsome Masculine DILFs Love Fucking "
                    "(19)"
                ),
                "ext": "mp4",
                "upload_date": "20261207",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _api_stream_media(self, webpage, page_url, video_id):
        if "/api/stream" not in (webpage or ""):
            return None
        path = urllib.parse.urlsplit(page_url).path.rstrip("/")
        filecode = path.rsplit("/", 1)[-1] if path else None
        if not filecode:
            match = re.search(
                r'getQueryParam\(["\']filecode["\']\)', webpage or "")
            if not match:
                return None
        base = "{0.scheme}://{0.netloc}".format(
            urllib.parse.urlsplit(page_url))
        payload = json.dumps({"filecode": filecode}).encode("utf-8")
        try:
            data = self._download_json(
                f"{base}/api/stream", video_id,
                note="Resolving source stream",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Referer": page_url,
                },
                fatal=False,
            )
        except (ExtractorError, ValueError, TypeError):
            return None
        if isinstance(data, dict):
            url = data.get("streaming_url")
            if isinstance(url, str) and url:
                return [url]
        return None

    def _resolve_source(self, urls, video_id):
        queue = []
        seen = set()
        for url in urls:
            if url and url not in seen:
                seen.add(url)
                queue.append((url, 0))
        pages = 0
        while queue and pages < 12:
            page_url, depth = queue.pop(0)
            pages += 1
            try:
                webpage = self._download_webpage(
                    page_url, video_id,
                    note=f"Resolving source {urllib.parse.urlsplit(page_url).hostname}",
                    fatal=False)
            except ExtractorError:
                continue
            if not webpage:
                continue

            media = _media_from_page(webpage, page_url)
            if media:
                return media, page_url
            media = self._api_stream_media(webpage, page_url, video_id)
            if media:
                return media, page_url

            if depth < 3:
                for link in _embed_links(webpage, page_url):
                    if link not in seen:
                        seen.add(link)
                        queue.append((link, depth + 1))
        return None, None

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)
        webpage_url = _canonical(webpage, url)

        graph = _ld_graph(webpage)
        videos = _typed(graph, "VideoObject")
        video = videos[0] if videos else {}

        title = _page_title(webpage, video)
        if not title:
            title = self._og_search_title(webpage, default=None)
        if not title:
            title = f"Video {video_id}"

        original = self._html_search_regex(
            r'rel="videolink"\s+href="([^"]+)"', webpage,
            "source URL", default=None)
        if not original:
            original = _clean_text(video.get("sameAs"))
        embed = _clean_text(video.get("embedUrl")) or self._og_search_property(
            "video", webpage, default=None)
        source_urls = [value for value in (embed, original) if value]

        media, source_page = self._resolve_source(source_urls, video_id)
        if not media:
            fallback = original or embed
            if fallback:
                return self.url_result(
                    fallback, video_id=video_id, video_title=title)
            raise ExtractorError(
                "No playable source found for this MyVidster bookmark",
                expected=True)

        formats = []
        seen = set()
        for media_url in media:
            media_url = urljoin(source_page or webpage_url, media_url)
            if media_url in seen:
                continue
            seen.add(media_url)
            if determine_ext(media_url) == "m3u8":
                formats.extend(self._extract_m3u8_formats(
                    media_url, video_id, "mp4", m3u8_id="hls",
                    fatal=False))
            else:
                formats.append({
                    "url": media_url,
                    "format_id": "source",
                    "ext": determine_ext(media_url) or "mp4",
                    "http_headers": {"Referer": source_page or webpage_url},
                })
        if not formats:
            raise ExtractorError(
                "Source returned no usable media formats", expected=True)

        thumbnail = None
        thumbs = video.get("thumbnailUrl")
        if isinstance(thumbs, list) and thumbs:
            thumbnail = _clean_text(thumbs[0])
        elif isinstance(thumbs, str):
            thumbnail = _clean_text(thumbs)
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage, default=None)
        if thumbnail:
            thumbnail = urljoin(webpage_url, thumbnail)

        uploader = None
        author = video.get("author")
        if isinstance(author, dict):
            uploader = _clean_text(author.get("name"))
        if not uploader:
            uploader = _clean_text(
                self._html_search_regex(
                    r"Bookmarked by:\s*<br\s*/?>\s*<a\b[^>]*>(.*?)</a>",
                    webpage, "bookmarker", default=None))

        description = _clean_text(video.get("description"))
        if description and "video bookmark collected by" in description.casefold():
            description = None

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        upload_date = _upload_date(video.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date
        if uploader:
            info["uploader"] = uploader
        if description:
            info["description"] = description
        tags = _tag_names(webpage)
        if tags:
            info["tags"] = tags
        return info

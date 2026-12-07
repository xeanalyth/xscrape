"""yt-dlp extractor for 12milf.com.

12milf is a WordPress/KingTube tube site.  Scene pages carry schema.org
``VideoObject`` metadata and a Clean Tube Player iframe whose base64 ``q=``
payload contains every MP4 source (240p, 360p, 480p, 720p).

The site may first return a tiny "Pagina laden" timezone gate.  Every request
therefore sends ``tm_ads_visitor_timezone=Europe/Berlin`` and the page download
is retried once if a gate is still returned.

There is no bundled 12milf extractor, so this plugin is the only IE for the
site.
"""

from __future__ import annotations

import base64
import datetime
import html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    str_or_none,
    url_or_none,
)

__all__ = ["TwelveMilfIE"]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_HTML_ACCEPT = (
    "text/html,application/xhtml+xml,application/xml;q=0.9,"
    "application/json;q=0.8,*/*;q=0.7"
)
_TIMEZONE_COOKIE = "tm_ads_visitor_timezone=Europe/Berlin"
_SITE = "https://www.12milf.com"
_STUDIO = "12MILF"
_IFRAME_RE = re.compile(
    r"<iframe\b[^>]*\bsrc=([\"'])(?P<src>[^\"']*player-x\.php[^\"']*)\1",
    re.S | re.I)


def _clean_text(value):
    text = re.sub(r"(?is)<br\s*/?>", "\n", value or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+([,.;:!?])", r"\1", html.unescape(text))
    return " ".join(text.split())


def _attr(tag, name):
    match = re.search(
        rf"\b{re.escape(name)}\s*=\s*([\"'])(.*?)\1", tag or "", re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _meta_content(text, key):
    for tag in re.findall(r"<meta\b[^>]*>", text or "", re.I):
        values = {_attr(tag, "itemprop"), _attr(tag, "property"), _attr(tag, "name")}
        if key in values:
            return _attr(tag, "content")
    return None


def _anchors(block):
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", block or "", re.S | re.I):
        attrs = match.group(1)
        href = _attr(attrs, "href") or ""
        if href:
            yield href, _clean_text(match.group(2)), attrs


def _dedupe(values):
    seen = set()
    result = []
    for value in values:
        text = _clean_text(value)
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _json_ld_nodes(text):
    nodes = []
    for match in re.finditer(
            r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
            text or "", re.S | re.I):
        raw = html.unescape(match.group(1)).strip()
        if not raw:
            continue
        try:
            import json
            data = json.loads(raw)
        except ValueError:
            continue
        if isinstance(data, dict) and isinstance(data.get("@graph"), list):
            nodes.extend(node for node in data["@graph"]
                         if isinstance(node, dict))
        elif isinstance(data, dict):
            nodes.append(data)
        elif isinstance(data, list):
            nodes.extend(node for node in data if isinstance(node, dict))
    return nodes


def _video_ld(text):
    for node in _json_ld_nodes(text):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "VideoObject" in kinds:
            return node
    return {}


def _parse_iso_duration(value):
    text = _clean_text(value)
    if not text:
        return None
    match = re.fullmatch(
        r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?)?",
        text, re.I)
    if not match:
        return None
    days, hours, minutes, seconds = match.groups()
    return int(
        int(days or 0) * 86400 + int(hours or 0) * 3600
        + int(minutes or 0) * 60 + float(seconds or 0))


def _iso_date(value):
    text = _clean_text(value)
    match = re.search(r"(?<!\d)(\d{4}-\d{2}-\d{2})(?!\d)", text)
    if match:
        return match.group(1)
    if text.isdigit() and len(text) == 10:
        try:
            return datetime.datetime.fromtimestamp(
                int(text), datetime.timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    return None


def _is_timezone_gate(body):
    if not body or len(body) > 8192:
        return False
    lowered = body.casefold()
    return (
        "pagina laden" in lowered
        or "tm_ads_visitor_timezone" in lowered
        or ("location.reload" in lowered and "<video" not in lowered)
    )


def _b64decode(value):
    text = urllib.parse.unquote(html.unescape(value or "")).strip()
    if not text:
        return ""
    text += "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text).decode("utf-8", "replace")
    except (ValueError, TypeError):
        return ""


def _decode_player(iframe_src):
    parsed = urllib.parse.urlsplit(html.unescape(iframe_src or ""))
    encoded = (urllib.parse.parse_qs(parsed.query).get("q") or [""])[0]
    decoded = _b64decode(encoded)
    if not decoded:
        return "", None
    if decoded.lstrip().startswith("<"):
        return html.unescape(decoded), None
    fields = urllib.parse.parse_qs(decoded, keep_blank_values=True)
    tag = (fields.get("tag") or [""])[0]
    return html.unescape(tag), _clean_text(
        (fields.get("post_id") or [""])[0]) or None


def _height_from(value):
    for match in re.finditer(r"(?<!\d)(\d{3,4})p(?!\d)", value or "", re.I):
        height = int(match.group(1))
        if 100 <= height <= 4320:
            return height
    return None


def _parse_player(player_html):
    formats = []
    seen = set()
    poster = None
    for tag in re.findall(r"<video\b[^>]*>", player_html or "", re.I):
        poster = _attr(tag, "poster") or poster
    for tag in re.findall(r"<source\b[^>]*>", player_html or "", re.I):
        src = _attr(tag, "src")
        if not src:
            continue
        src = html.unescape(src).strip()
        if src in seen:
            continue
        seen.add(src)
        label = _attr(tag, "label") or ""
        height = _height_from(label) or _height_from(src)
        fmt = {
            "url": src,
            "format_id": label or (f"{height}p" if height else "source"),
            "ext": determine_ext(src, "mp4"),
        }
        if height:
            fmt["height"] = height
            fmt["format_note"] = f"{height}p"
        formats.append(fmt)
    formats.sort(key=lambda fmt: fmt.get("height") or 0)
    return formats, poster


def _find_sources(webpage):
    for match in _IFRAME_RE.finditer(webpage or ""):
        player_html, post_id = _decode_player(match.group("src"))
        if player_html:
            formats, poster = _parse_player(player_html)
            if formats:
                return formats, poster, post_id
    return [], None, None


def _tags_block(webpage):
    match = re.search(
        r'<div[^>]+class="[^"]*\btags-list\b[^"]*"[^>]*>(.*?)</div>',
        webpage or "", re.S | re.I)
    return match.group(1) if match else ""


def _scene_links(webpage):
    performers = []
    categories = []
    tags = []
    for href, label, _attrs in _anchors(_tags_block(webpage)):
        if not label:
            continue
        path = urllib.parse.urlsplit(href).path
        if "/actor/" in path:
            performers.append(label)
        elif "/c/" in path:
            categories.append(label)
        elif "/tag/" in path:
            tags.append(label)
    return _dedupe(performers), _dedupe(categories), _dedupe(tags)


class TwelveMilfIE(InfoExtractor):
    _VALID_URL = r"""(?x)
        https?://(?:www\.)?12milf\.com/
        (?:(?:bg|cs|da|de|el|es|fi|fr|hu|it|nl|no|pl|pt|ro|sr|sk|sl|sv)/)?
        (?P<id>
            (?!(?:actor|actors|c|categories|tags|contact|dmca-en|feed|search|
                  page|wp-json|wp-content|wp-admin|o|video-images)(?:/|$))
            [^/?#]+
        )/?
        (?:[?#].*)?
    $
    """
    _TESTS = [{
        "url": "https://www.12milf.com/helena-prices-steamy-solo-show/",
        "info_dict": {
            "id": "60479",
            "display_id": "helena-prices-steamy-solo-show",
            "ext": "mp4",
            "title": "Helena Price\u2019s Steamy Solo Show",
            "duration": 487,
            "upload_date": "20261023",
            "age_limit": 18,
            "thumbnail": "https://12milf.com/video-images/"
                         "27d3cd69-d428-4a45-bec9-ab3b307f89ce/poster.jpg",
            "cast": ["Helena Price"],
            "categories": [
                "Big Ass", "Brunette", "Female Orgasm", "HD Porn",
                "Masturbation", "MILF", "Pornstar", "Small Tits",
                "Solo Female"],
        },
        "params": {"skip_download": True},
    }, {
        "url": "https://www.12milf.com/fr/helena-prices-steamy-solo-show/",
        "only_matching": True,
    }]

    def _download_page(self, url, video_id):
        headers = {
            "User-Agent": _USER_AGENT,
            "Accept": _HTML_ACCEPT,
            "Cookie": _TIMEZONE_COOKIE,
            "Referer": _SITE + "/",
        }
        webpage = self._download_webpage(
            url, video_id, note="Downloading scene page", headers=headers)
        if _is_timezone_gate(webpage):
            self.report_warning(
                "12milf returned its timezone gate; retrying with "
                f"{_TIMEZONE_COOKIE}")
            webpage = self._download_webpage(
                url, video_id, note="Retrying scene page", headers=headers)
        if _is_timezone_gate(webpage):
            raise ExtractorError(
                "12milf still returned its timezone gate; set a "
                f"{_TIMEZONE_COOKIE} cookie or retry later.", expected=True)
        return webpage

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        slug = mobj.group("id")
        page_url = re.sub(
            r"^https?://(?:www\.)?12milf\.com",
            "https://www.12milf.com", url)
        webpage = self._download_page(page_url, slug)

        ld = _video_ld(webpage)
        formats, poster, embed_post_id = _find_sources(webpage)
        if not formats:
            content_url = url_or_none(
                _meta_content(webpage, "contentUrl")
            ) or url_or_none(ld.get("contentUrl"))
            if content_url:
                formats = [{
                    "url": content_url,
                    "format_id": "720p",
                    "ext": determine_ext(content_url, "mp4"),
                    "height": 720,
                    "format_note": "720p",
                }]
        if not formats:
            raise ExtractorError(
                "No downloadable video sources found", expected=True)

        post_id = embed_post_id
        if not post_id:
            post_id = (
                self._search_regex(
                    r'<article[^>]+\bid="post-(\d+)"', webpage, "post id",
                    default=None)
                or self._search_regex(
                    r'\bdata-post-id="(\d+)"', webpage, "post id",
                    default=None))

        title = _clean_text(self._search_regex(
            r"<h1[^>]*>(.*?)</h1>", webpage, "title", default=None))
        if not title:
            title = _clean_text(ld.get("name")) or _clean_text(
                _meta_content(webpage, "og:title"))
        if not title:
            title = _clean_text(self._html_extract_title(webpage, default=""))
            title = re.split(
                r"\s+[|\-]\s+(?:12\s*milf|MILF PORN)", title)[0].strip()
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        description = _clean_text(self._search_regex(
            r'<div[^>]+class="[^"]*\btm-video-desc__content\b[^"]*"[^>]*>'
            r"(.*?)</div>", webpage, "description", default=None))
        if not description:
            description = _clean_text(
                _meta_content(webpage, "description")
                or _meta_content(webpage, "og:description")
                or ld.get("description")) or None

        thumbnail = (
            url_or_none(_meta_content(webpage, "thumbnailUrl"))
            or url_or_none(_meta_content(webpage, "og:image"))
            or url_or_none(poster))
        if not thumbnail:
            value = ld.get("thumbnailUrl")
            if isinstance(value, list):
                thumbnail = next(
                    (url_or_none(item) for item in value if url_or_none(item)),
                    None)
            else:
                thumbnail = url_or_none(value)

        duration = (
            _parse_iso_duration(_meta_content(webpage, "duration"))
            or _parse_iso_duration(ld.get("duration"))
            or int_or_none(_meta_content(webpage, "duration")))

        upload_date = None
        date_value = (
            _meta_content(webpage, "uploadDate")
            or ld.get("uploadDate")
            or _meta_content(webpage, "datePublished")
            or ld.get("datePublished"))
        date = _iso_date(date_value)
        if date:
            upload_date = date.replace("-", "")

        cast, categories, tags = _scene_links(webpage)
        canonical = (
            url_or_none(_meta_content(webpage, "og:url"))
            or url_or_none(ld.get("url"))
            or page_url)

        for fmt in formats:
            fmt["http_headers"] = {
                "Referer": canonical,
                "User-Agent": _USER_AGENT,
            }

        info = {
            "id": str_or_none(post_id) or slug,
            "display_id": slug,
            "title": title,
            "formats": formats,
            "ext": "mp4",
            "description": description,
            "thumbnail": thumbnail,
            "duration": duration,
            "upload_date": upload_date,
            "webpage_url": canonical,
            "age_limit": 18,
            "cast": cast,
            "categories": categories,
            "tags": _dedupe(categories + tags),
            "uploader": _STUDIO,
            "uploader_id": "12milf",
        }
        return info

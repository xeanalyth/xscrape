"""Local yt-dlp extractor override for xvideos.com.

The bundled extractor still looks for ``setVideoUrlHigh``/``setVideoUrlLow``/
``setVideoHLS`` calls in the video page.  The current desktop page no longer
contains those calls; instead the player fetches its URLs from::

    /html5player/getvideo/<encoded_id_video>/<id_cdn>

That endpoint returns JSON with ``hls``, ``mp4_low`` and ``mp4_high`` fields
and does not require JavaScript.  Embed pages still expose the older
``setVideoUrl*`` calls, so both paths are handled here.

``xvideos.red`` (premium RED) pages use the same URL shape, but the player
endpoint answers HTTP 403 with a JSON error for non-members.  The extractor
matches those URLs so the site's own message (for example, "You need to be a
RED member to access this feature") reaches the caller instead of a generic
unsupported-URL or no-formats error.  With a RED member cookie jar the same
endpoint returns the playable URLs.
"""

import html
import re
from urllib.parse import unquote, urljoin

from yt_dlp.extractor.xvideos import XVideosIE as _BuiltinXVideosIE
from yt_dlp.utils import (
    ExtractorError,
    clean_html,
    determine_ext,
    int_or_none,
    parse_count,
    parse_duration,
    parse_iso8601,
    parse_resolution,
    str_or_none,
    url_or_none,
)

DESKTOP_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
)

PLAYER_URL = "https://www.xvideos.com"


def _absolute(value):
    """Turn a page-relative or protocol-relative URL into an absolute one."""
    value = str_or_none(value)
    if not value:
        return None
    if value.startswith("//"):
        value = f"https:{value}"
    return url_or_none(value)


def _clean(value):
    value = str_or_none(value)
    return clean_html(value) if value else None


def _dedupe(values):
    seen = set()
    result = []
    for value in values:
        if not value:
            continue
        key = str(value).casefold()
        if key not in seen:
            seen.add(key)
            result.append(str(value))
    return result


def _interaction_count(value):
    """Return ``userInteractionCount`` from a JSON-LD interaction object."""
    if isinstance(value, dict):
        count = int_or_none(value.get("userInteractionCount"))
        if count is not None:
            return count
        return next(
            (count for item in value.values()
             if (count := _interaction_count(item)) is not None),
            None,
        )
    if isinstance(value, list):
        return next(
            (count for item in value
             if (count := _interaction_count(item)) is not None),
            None,
        )
    return None


class XVideosIE(_BuiltinXVideosIE, plugin_name="local"):
    _VALID_URL = r"""(?x)
                    https?://
                        (?:
                            (?:[^/]+\.)?xvideos2?\.com/video\.?|
                            (?:[^/]+\.)?xvideos\.es/video\.?|
                            (?:[^/]+\.)?xvideos\.red/video\.?|
                            (?:www|flashservice)\.xvideos\.com/embedframe/|
                            static-hw\.xvideos\.com/swf/xv-player\.swf\?.*?\bid_video=
                        )
                        (?P<id>[0-9a-z]+)
                    """
    _TESTS = [{
        "url": (
            "https://www.xvideos.com/video.ahltct2658/hsf-straight/0/"
            "ass_traffic_gaping_asshole_for_this_anal_loving_nympho"
        ),
        "info_dict": {
            "id": "ahltct2658",
            "ext": "mp4",
            "title": (
                "Ass Traffic Gaping asshole for this anal loving nympho"
            ),
            "duration": 909,
            "timestamp": 1424278290,
            "upload_date": "20150218",
            "uploader": "Ass Traffic",
            "age_limit": 18,
        },
        "params": {"skip_download": "m3u8"},
    }, {
        "url": "https://www.xvideos.com/embedframe/ahltct2658",
        "only_matching": True,
    }, {
        "url": "https://www.xvideos.es/video.ahltct2658/_",
        "only_matching": True,
    }, {
        "url": "https://fr.xvideos.com/video.ahltct2658/_",
        "only_matching": True,
    }]

    def _page_has_player(self, webpage):
        return bool(
            re.search(
                r"setEncodedIdVideo\(|\"encoded_id_video\"|"
                r"flv_url=|setVideoUrlLow\(|setVideoUrlHigh\(|"
                r"setVideoHLS\(",
                webpage,
            )
        )

    def _download_page(self, url, video_id):
        """Download the desktop page, falling back to a mobile user agent.

        Age/verification interstitials are served to the desktop UA in some
        regions but not to the mobile UA.  The same URL is used for both
        requests, matching the xhamster plugin's fallback behaviour.
        """
        webpage = urlh = None
        desktop_error = None
        try:
            webpage, urlh = self._download_webpage_handle(
                url, video_id,
                note="Downloading video page",
                headers={"User-Agent": DESKTOP_UA},
            )
        except ExtractorError as error:
            desktop_error = error

        if webpage and self._page_has_player(webpage):
            return webpage, urlh

        try:
            mobile_webpage, mobile_urlh = self._download_webpage_handle(
                url, video_id,
                note="Downloading video page (mobile)",
                headers={"User-Agent": MOBILE_UA},
            )
        except ExtractorError:
            if webpage is None:
                if desktop_error:
                    raise desktop_error
                raise
            return webpage, urlh

        if mobile_webpage and (
                self._page_has_player(mobile_webpage) or not webpage):
            return mobile_webpage, mobile_urlh
        if webpage is None and mobile_webpage is None:
            if desktop_error:
                raise desktop_error
            raise ExtractorError(
                "Unable to download video page", expected=True)
        return webpage or mobile_webpage, urlh or mobile_urlh

    def _extract_encoded_id(self, webpage, video_id):
        return self._search_regex(
            (
                r"setEncodedIdVideo\(\s*['\"](?P<id>[^'\"]+)['\"]",
                r'"encoded_id_video"\s*:\s*"(?P<id>[^"]+)"',
            ),
            webpage, "encoded video id", default=None, group="id",
        )

    def _extract_id_cdn(self, webpage):
        return self._search_regex(
            (
                r"setIdCdnHLS\(\s*['\"](?P<id>[^'\"]+)['\"]",
                r'"hls_idcdn"\s*:\s*(?P<id>\d+)',
                r"setIdCDN\(\s*['\"](?P<id>[^'\"]+)['\"]",
            ),
            webpage, "CDN id", default=None, group="id",
        )

    def _call_url(self, webpage, name):
        value = self._search_regex(
            rf"{name}\(\s*(['\"])(?P<url>(?:https?:)?//.+?)\1",
            webpage, f"{name} URL", default=None, group="url",
        )
        return _absolute(value)

    def _player_url(self, webpage, name):
        return self._call_url(webpage, f"setVideo{name}")

    def _flv_urls(self, webpage):
        for value in re.findall(r"flv_url=([^&\"'<>\s]+)", webpage):
            # URLs here are form-encoded and may contain HTML entities.
            yield _absolute(html.unescape(unquote(value)))

    def _video_json_ld(self, webpage, video_id):
        for item in self._yield_json_ld(webpage, video_id, fatal=False):
            if not isinstance(item, dict):
                continue
            types = item.get("@type")
            types = [types] if isinstance(types, str) else types or []
            if any("VideoObject" in str(kind) for kind in types):
                return item
        return {}

    def _xv_conf(self, webpage, video_id):
        conf = self._search_json(
            r"window\.xv\.conf\s*=\s*", webpage, "xv config",
            video_id, fatal=False,
        )
        return conf if isinstance(conf, dict) else {}

    def _download_player_urls(self, page_url, encoded_id, id_cdn):
        """Ask the player's XHR endpoint for the current media URLs."""
        path = f"/html5player/getvideo/{encoded_id}"
        candidates = [f"{path}/{id_cdn}"] if id_cdn else []
        candidates.append(path)
        headers = {
            "User-Agent": DESKTOP_UA,
            "Referer": page_url,
            "X-Requested-With": "XMLHttpRequest",
        }
        for candidate in candidates:
            rpc_url = urljoin(page_url, candidate)
            data = self._download_json(
                rpc_url, encoded_id,
                note="Downloading video URL configuration",
                headers=headers, fatal=False, expected_status=403,
            )
            if not isinstance(data, dict) or data.get("exist") is False:
                continue
            if data.get("hls") or data.get("mp4_high") or data.get("mp4_low"):
                return data
            # RED/premium pages return a JSON error body with HTTP 403 rather
            # than media URLs.  Surface that message instead of falling
            # through to the generic "No video formats found" error.
            if data.get("result") is False:
                message = _clean(data.get("message"))
                if message:
                    raise ExtractorError(message, expected=True)
        return {}

    def _append_direct_format(self, formats, seen, url, format_id, referer):
        url = _absolute(url)
        if not url:
            return
        # The signed query token changes per request; dedupe on the path.
        key = url.split("?", 1)[0]
        if key in seen:
            return
        seen.add(key)

        resolution = parse_resolution(url) or {}
        height = int_or_none(resolution.get("height"))
        format_info = {
            "url": url,
            "format_id": format_id,
            "ext": determine_ext(url, "mp4"),
            "http_headers": {"Referer": referer},
        }
        if height:
            format_info["height"] = height
        else:
            format_info["quality"] = -1
        formats.append(format_info)

    def _extract_formats(self, webpage, video_id, page_url, encoded_id,
                         id_cdn, json_ld):
        hls_url = self._player_url(webpage, "HLS")
        low_url = self._player_url(webpage, "UrlLow")
        high_url = self._player_url(webpage, "UrlHigh")
        flv_urls = list(self._flv_urls(webpage))

        # The main page no longer publishes any of the setVideoUrl* calls.
        # Ask the player endpoint when the page is missing HLS or MP4 URLs.
        if not (hls_url and (low_url or high_url)):
            rpc = self._download_player_urls(page_url, encoded_id, id_cdn)
            hls_url = hls_url or _absolute(rpc.get("hls"))
            low_url = low_url or _absolute(rpc.get("mp4_low"))
            high_url = high_url or _absolute(rpc.get("mp4_high"))

        # JSON-LD still carries a direct 360p URL; keep it as a fallback.
        content_url = _absolute(json_ld.get("contentUrl"))

        formats = []
        seen = set()
        if hls_url:
            hls_formats = self._extract_m3u8_formats(
                hls_url, video_id, "mp4",
                entry_protocol="m3u8_native", m3u8_id="hls",
                fatal=False, headers={"Referer": page_url},
            )
            for format_info in hls_formats:
                format_info.setdefault(
                    "http_headers", {}).setdefault("Referer", page_url)
            formats.extend(hls_formats)

        self._append_direct_format(
            formats, seen, high_url, "mp4-high", page_url)
        self._append_direct_format(
            formats, seen, low_url, "mp4-low", page_url)
        self._append_direct_format(
            formats, seen, content_url, "mp4-json-ld", page_url)
        for flv_url in flv_urls:
            self._append_direct_format(
                formats, seen, flv_url, "flv", page_url)

        if not formats:
            raise ExtractorError(
                "No video formats found; xvideos may be showing an age or "
                "verification page. Try a different proxy or region.",
                expected=True,
            )
        return formats

    def _thumbnails(self, webpage, json_ld):
        urls = []

        def add(value):
            if isinstance(value, str):
                urls.append(value)
            elif isinstance(value, list):
                for item in value:
                    add(item)
            elif isinstance(value, dict):
                add(value.get("url") or value.get("contentUrl"))

        add(json_ld.get("thumbnailUrl"))
        add(self._og_search_thumbnail(webpage, default=None))
        add(self._call_url(webpage, "setThumbUrl"))
        add(self._call_url(webpage, "setThumbUrl169"))
        return [url for url in _dedupe(map(_absolute, urls)) if url]

    def _real_extract(self, url):
        url_id = self._match_id(url).lower()

        if "xv-player.swf" in url:
            # The SWF URL only carries the numeric/encoded id.
            separator = "" if url_id.isdigit() else "."
            url = f"{PLAYER_URL}/video{separator}{url_id}/_"

        webpage, urlh = self._download_page(url, url_id)
        page_url = getattr(urlh, "url", None) or url

        inline_error = self._html_search_regex(
            r"<h1[^>]*class=[\"'][^\"']*inlineError[^\"']*[\"'][^>]*>"
            r"(?P<error>.+?)</h1>",
            webpage, "error", default=None, group="error",
        )
        if inline_error:
            raise ExtractorError(
                f"{self.IE_NAME} said: {inline_error}", expected=True)

        json_ld = self._video_json_ld(webpage, url_id)
        conf = self._xv_conf(webpage, url_id)
        data = conf.get("data") if isinstance(conf.get("data"), dict) else {}

        encoded_id = self._extract_encoded_id(webpage, url_id) or url_id
        id_cdn = self._extract_id_cdn(webpage)
        title = (
            _clean(json_ld.get("name"))
            or self._html_search_regex(
                r"setVideoTitle\(\s*(['\"])(?P<title>(?:(?!\1).)+)\1",
                webpage, "title", default=None, group="title")
            or self._og_search_title(webpage, default=None)
        )
        if not title:
            raise ExtractorError("Could not find video title", expected=True)

        thumbnails = self._thumbnails(webpage, json_ld)
        duration = (
            int_or_none(self._og_search_property(
                "duration", webpage, default=None))
            or int_or_none(json_ld.get("duration"))
            or parse_duration(json_ld.get("duration"))
            or int_or_none(self._search_regex(
                r"setVideoFullDuration\(\s*(?P<duration>\d+)",
                webpage, "duration", default=None, group="duration"))
        )
        upload_date_raw = str_or_none(json_ld.get("uploadDate"))
        timestamp = parse_iso8601(upload_date_raw)
        upload_date = None
        if upload_date_raw:
            match = re.match(r"(\d{4})-(\d{2})-(\d{2})", upload_date_raw)
            if match:
                upload_date = "".join(match.groups())

        view_count = _interaction_count(json_ld.get("interactionStatistic"))
        if view_count is None:
            view_count = parse_count(self._html_search_regex(
                r'<div[^>]+id="v-views".*?<strong[^>]*>'
                r'(?P<count>[\d,.]+)</strong>',
                webpage, "view count", default=None, group="count"))
        like_count = parse_count(self._html_search_regex(
            r'class="rating-good-nbr"[^>]*>(?P<count>[^<]+)',
            webpage, "like count", default=None, group="count"))
        dislike_count = parse_count(self._html_search_regex(
            r'class="rating-bad-nbr"[^>]*>(?P<count>[^<]+)',
            webpage, "dislike count", default=None, group="count"))

        models = data.get("video_models")
        cast = []
        if isinstance(models, dict):
            for model in models.values():
                if isinstance(model, dict):
                    cast.append(_clean(model.get("name")))
        cast = [name for name in _dedupe(cast) if name]

        tags = data.get("video_tags")
        if not isinstance(tags, list):
            tags = re.findall(
                r'<a[^>]+class="[^"]*\bis-keyword\b[^"]*"[^>]*>'
                r'([^<]+)</a>', webpage)
        tags = [tag for tag in _dedupe(map(_clean, tags)) if tag]

        uploader = self._html_search_regex(
            r'<li[^>]+class="main-uploader".*?'
            r'<span[^>]+class="name"[^>]*>(?:<[^>]+>)*\s*'
            r'(?P<name>[^<]+)',
            webpage, "uploader", default=None, group="name",
        ) or _clean(data.get("uploader"))
        uploader_url_value = str_or_none(data.get("uploader_url"))
        uploader_url = (
            url_or_none(urljoin(page_url, uploader_url_value))
            if uploader_url_value else None
        )

        formats = self._extract_formats(
            webpage, encoded_id, page_url, encoded_id, id_cdn, json_ld)

        return {
            "id": encoded_id,
            "display_id": url_id,
            "title": title,
            "description": (
                _clean(json_ld.get("description"))
                or self._og_search_description(webpage, default=None)
            ),
            "timestamp": timestamp,
            "upload_date": upload_date,
            "uploader": uploader,
            "uploader_id": str_or_none(data.get("uploader")),
            "uploader_url": uploader_url,
            "cast": cast,
            "tags": tags,
            "duration": duration,
            "view_count": view_count,
            "like_count": like_count,
            "dislike_count": dislike_count,
            "comment_count": int_or_none(self._search_regex(
                r"\bnb-comments-(?P<count>\d+)", webpage,
                "comment count", default=None, group="count")),
            "age_limit": 18,
            "thumbnail": thumbnails[0] if thumbnails else None,
            "thumbnails": [{"url": thumbnail} for thumbnail in thumbnails],
            "webpage_url": (
                self._og_search_url(webpage, default=None)
                or getattr(urlh, "url", None)
                or url
            ),
            "formats": formats,
            "_format_sort_fields": ("res", "proto:m3u8", "tbr"),
        }

"""yt-dlp extractor plugin for Pornhub scene pages.

Scene-focused vendored copy of the built-in ``PornHubIE``. It keeps the
``view_video.php``/``video/show``, ``/embed/`` and ``/shorties/`` URL forms for
the ``pornhub.com``/``.net``/``.org`` hosts (including premium and language
subdomains), the age-gate cookies and optional netrc login, and the
``mediaDefinitions``/HLS/MP4 extraction path.

Playlist, user, channel and paged-list support from the official extractor is
deliberately omitted; use the Stash scraper or the built-in extractor for those
pages. Browser impersonation is requested for page and media requests because
Pornhub redirects some plain HTTP clients to the homepage; yt-dlp uses
``curl_cffi`` for this when it is installed.
"""

from __future__ import annotations

import functools
import operator
import re

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    NO_DEFAULT,
    ExtractorError,
    clean_html,
    determine_ext,
    format_field,
    int_or_none,
    merge_dicts,
    parse_qs,
    remove_quotes,
    remove_start,
    str_to_int,
    url_or_none,
    urlencode_postdata,
)
from yt_dlp.utils.traversal import find_elements, traverse_obj

__all__ = ["PornHubIE"]


def _media_definitions_urls(media_definitions):
    """Return unique ``(url, quality)`` pairs from a ``mediaDefinitions`` list."""
    urls = []
    seen = set()
    if not isinstance(media_definitions, list):
        return urls
    for definition in media_definitions:
        if not isinstance(definition, dict):
            continue
        video_url = definition.get("videoUrl")
        if not video_url or not isinstance(video_url, str):
            continue
        if video_url in seen:
            continue
        seen.add(video_url)
        urls.append((video_url, int_or_none(definition.get("quality"))))
    return urls


class PornHubBaseIE(InfoExtractor):
    _NETRC_MACHINE = "pornhub"
    _PORNHUB_HOST_RE = r"(?P<host>pornhub(?:premium)?\.(?:com|net|org))"

    @staticmethod
    def _get_headers(host):
        return {
            # Origin and Referer are needed for manifest requests; without
            # them Pornhub answers with HTTP 412.
            "Origin": f"https://www.{host}",
            "Referer": f"https://www.{host}/",
        }

    def _download_webpage_handle(self, *args, **kwargs):
        ret = super()._download_webpage_handle(*args, **kwargs)

        if not ret:
            return ret

        webpage, urlh = ret

        if any(re.search(pattern, webpage) for pattern in (
                r'<body\b[^>]+\bonload=["\']go\(\)',
                r'document\.cookie\s*=\s*["\']RNKEY=',
                r'document\.location\.reload\(true\)')):
            # The official extractor runs PhantomJS to solve this JavaScript
            # challenge. Browser impersonation normally avoids it; when it
            # does not, report the block instead of failing on the title.
            raise ExtractorError(
                "Pornhub returned its JavaScript age/anti-bot challenge. "
                "Install curl_cffi so yt-dlp can impersonate a browser, or "
                "retry later.",
                expected=True)

        return webpage, urlh

    def _real_initialize(self):
        self._logged_in = False

    def _set_age_cookies(self, host):
        self._set_cookie(host, "age_verified", "1")
        self._set_cookie(host, "accessAgeDisclaimerPH", "1")  # site sets "2"
        self._set_cookie(host, "accessAgeDisclaimerUK", "1")
        self._set_cookie(host, "accessPH", "1")

    def _login(self, host):
        if self._logged_in:
            return

        site = host.split(".")[0]

        # pornhub and pornhubpremium have separate accounts, so allow
        # credentials for both while keeping the same video ids.
        username, password = self._get_login_info(netrc_machine=site)
        if username is None:
            return

        login_url = "https://www.{}/{}login".format(
            host, "premium/" if "premium" in host else "")
        login_page = self._download_webpage(
            login_url, None, f"Downloading {site} login page",
            impersonate=True)

        def is_logged(webpage):
            return any(re.search(pattern, webpage) for pattern in (
                r'id="profileMenuDropdown"',
                r'class="ph-icon-logout"'))

        if is_logged(login_page):
            self._logged_in = True
            return

        login_form = self._hidden_inputs(login_page)
        login_form.update({
            "email": username,
            "password": password,
        })

        response = self._download_json(
            f"https://www.{host}/front/authenticate", None,
            f"Logging in to {site}",
            data=urlencode_postdata(login_form),
            headers={
                "Content-Type": (
                    "application/x-www-form-urlencoded; charset=UTF-8"),
                "Referer": login_url,
                "X-Requested-With": "XMLHttpRequest",
            }, impersonate=True)

        if response.get("success") == "1":
            self._logged_in = True
            return

        message = response.get("message")
        if message is not None:
            raise ExtractorError(
                f"Unable to login: {message}", expected=True)

        raise ExtractorError("Unable to log in")


class PornHubIE(PornHubBaseIE):
    IE_DESC = "PornHub scenes"
    _VALID_URL = rf"""(?x)
                    https?://
                        (?:
                            (?:[a-zA-Z0-9.-]+\.)?
                            {PornHubBaseIE._PORNHUB_HOST_RE}
                            /(?:
                                (?:view_video\.php|video/show)\?viewkey=
                                | embed/
                                | shorties/
                            )
                        )
                        (?P<id>[\da-z]+)
                    """
    _EMBED_REGEX = [
        r'<iframe[^>]+?src=["\'](?P<url>(?:https?:)?//(?:www\.)?pornhub(?:premium)?\.(?:com|net|org)/embed/[\da-z]+)'
    ]
    _TESTS = [{
        "url": "https://pornhub.com/view_video.php?viewkey=ph59fc6d2be90ab",
        "only_matching": True,
    }, {
        "url": "https://www.pornhub.com/view_video.php?viewkey=ph5af5fef7c2aa7",
        "only_matching": True,
    }, {
        "url": "https://www.pornhub.com/video/show?viewkey=648719015",
        "only_matching": True,
    }, {
        "url": "https://www.pornhub.com/embed/ph59fc6d2be90ab",
        "only_matching": True,
    }, {
        "url": "https://www.pornhub.com/shorties/ph59fc6d2be90ab",
        "only_matching": True,
    }, {
        "url": "https://www.pornhub.net/view_video.php?viewkey=203640933",
        "only_matching": True,
    }, {
        "url": "https://www.pornhub.org/view_video.php?viewkey=203640933",
        "only_matching": True,
    }, {
        "url": "https://de.pornhub.com/view_video.php?viewkey=ph5af5fef7c2aa7",
        "only_matching": True,
    }, {
        "url": "https://www.pornhubpremium.com/view_video.php?viewkey=ph5e4acdae54a82",
        "only_matching": True,
    }]

    def _extract_count(self, pattern, webpage, name):
        return str_to_int(self._search_regex(
            pattern, webpage, f"{name} count", default=None))

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        host = mobj.group("host") or "pornhub.com"
        video_id = mobj.group("id")

        self._login(host)
        self._set_age_cookies(host)

        def dl_webpage(platform):
            self._set_cookie(host, "platform", platform)
            webpage, urlh = self._download_webpage_handle(
                f"https://www.{host}/view_video.php?viewkey={video_id}",
                video_id, f"Downloading {platform} webpage",
                impersonate=True)
            if parse_qs(urlh.url).get("viewkey", [None])[-1] != video_id:
                raise ExtractorError(
                    "Redirection detected; the video may be deleted or require "
                    "login", expected=True)
            return webpage

        webpage = dl_webpage("pc")

        error_msg = self._html_search_regex(
            (r'(?s)<div[^>]+class=(["\'])(?:(?!\1).)*\b(?:removed|userMessageSection)\b(?:(?!\1).)*\1[^>]*>(?P<error>.+?)</div>',
             r'(?s)<section[^>]+class=["\']noVideo["\'][^>]*>(?P<error>.+?)</section>'),
            webpage, "error message", default=None, group="error")
        if error_msg:
            error_msg = re.sub(r"\s+", " ", error_msg)
            raise ExtractorError(
                f"PornHub said: {error_msg}",
                expected=True, video_id=video_id)

        if any(re.search(pattern, webpage) for pattern in (
                r'class=["\']geoBlocked["\']',
                r">\s*This content is unavailable in your country")):
            self.raise_geo_restricted()

        # The flashvars title contains whitespace instead of non-ASCII
        # characters, so prefer the meta tag and page markup.
        title = self._html_search_meta(
            "twitter:title", webpage, default=None) or self._html_search_regex(
            (r'(?s)<h1[^>]+class=["\']title["\'][^>]*>(?P<title>.+?)</h1>',
             r'<div[^>]+data-video-title=(["\'])(?P<title>(?:(?!\1).)+)\1',
             r'shareTitle["\']\s*[=:]\s*(["\'])(?P<title>(?:(?!\1).)+)\1'),
            webpage, "title", group="title")

        video_urls = []
        video_urls_set = set()
        subtitles = {}

        flashvars = self._parse_json(
            self._search_regex(
                r"var\s+flashvars_\d+\s*=\s*({.+?});", webpage,
                "flashvars", default="{}"),
            video_id)
        if flashvars:
            subtitle_url = url_or_none(flashvars.get("closedCaptionsFile"))
            if subtitle_url:
                subtitles.setdefault("en", []).append({
                    "url": subtitle_url,
                    "ext": "srt",
                })
            thumbnail = flashvars.get("image_url")
            duration = int_or_none(flashvars.get("video_duration"))
            for video_url, quality in _media_definitions_urls(
                    flashvars.get("mediaDefinitions")):
                if video_url in video_urls_set:
                    continue
                video_urls_set.add(video_url)
                video_urls.append((video_url, quality))
        else:
            thumbnail, duration = [None] * 2

        def extract_js_vars(webpage, pattern, default=NO_DEFAULT):
            assignments = self._search_regex(
                pattern, webpage, "encoded url", default=default)
            if not assignments:
                return {}

            assignments = assignments.split(";")

            js_vars = {}

            def parse_js_value(inp):
                inp = re.sub(r"/\*(?:(?!\*/).)*?\*/", "", inp)
                if "+" in inp:
                    inps = inp.split("+")
                    return functools.reduce(
                        operator.concat, map(parse_js_value, inps))
                inp = inp.strip()
                if inp in js_vars:
                    return js_vars[inp]
                return remove_quotes(inp)

            for assn in assignments:
                assn = assn.strip()
                if not assn:
                    continue
                assn = re.sub(r"var\s+", "", assn)
                vname, value = assn.split("=", 1)
                js_vars[vname] = parse_js_value(value)
            return js_vars

        def add_video_url(video_url):
            v_url = url_or_none(video_url)
            if not v_url:
                return
            if v_url in video_urls_set:
                return
            video_urls.append((v_url, None))
            video_urls_set.add(v_url)

        def parse_quality_items(quality_items):
            q_items = self._parse_json(quality_items, video_id, fatal=False)
            if not isinstance(q_items, list):
                return
            for item in q_items:
                if isinstance(item, dict):
                    add_video_url(item.get("url"))

        if not video_urls:
            format_prefixes = ("media", "quality", "qualityItems")
            js_vars = extract_js_vars(
                webpage,
                r"(var\s+(?:{})_.+)".format("|".join(format_prefixes)),
                default=None)
            if js_vars:
                for key, format_url in js_vars.items():
                    if key.startswith(format_prefixes[-1]):
                        parse_quality_items(format_url)
                    elif any(key.startswith(prefix)
                             for prefix in format_prefixes[:2]):
                        add_video_url(format_url)
            if not video_urls and re.search(
                    r'<[^>]+\bid=["\']lockedPlayer', webpage):
                raise ExtractorError(
                    f"Video {video_id} is locked", expected=True)

        if not video_urls:
            js_vars = extract_js_vars(
                dl_webpage("tv"), r"(var.+?mediastring.+?)</script>")
            add_video_url(js_vars["mediastring"])

        for mobj in re.finditer(
                r'<a[^>]+\bclass=["\']downloadBtn\b[^>]+\bhref=(["\'])(?P<url>(?:(?!\1).)+)\1',
                webpage):
            video_url = mobj.group("url")
            if video_url not in video_urls_set:
                video_urls.append((video_url, None))
                video_urls_set.add(video_url)

        upload_date = None
        formats = []

        def add_format(format_url, height=None):
            headers = self._get_headers(host)
            ext = determine_ext(format_url)
            if ext == "mpd":
                formats.extend(self._extract_mpd_formats(
                    format_url, video_id, mpd_id="dash", fatal=False,
                    headers=headers))
                return
            if ext == "m3u8":
                formats.extend(self._extract_m3u8_formats(
                    format_url, video_id, "mp4",
                    entry_protocol="m3u8_native", m3u8_id="hls", fatal=False,
                    headers=headers))
                return
            if not height:
                height = int_or_none(self._search_regex(
                    r"(?P<height>\d+)[pP]?_\d+[kK]", format_url, "height",
                    default=None))
            formats.append({
                "url": format_url,
                "format_id": format_field(height, None, "%dp"),
                "height": height,
            })

        for video_url, height in video_urls:
            if not upload_date:
                upload_date = self._search_regex(
                    r"/(\d{6}/\d{2})/", video_url, "upload data",
                    default=None)
                if upload_date:
                    upload_date = upload_date.replace("/", "")
            if "/video/get_media" in video_url:
                medias = self._download_json(
                    video_url, video_id, fatal=False, impersonate=True)
                if isinstance(medias, list):
                    for media in medias:
                        if not isinstance(media, dict):
                            continue
                        video_url = url_or_none(media.get("videoUrl"))
                        if not video_url:
                            continue
                        height = int_or_none(media.get("quality"))
                        add_format(video_url, height)
                continue
            add_format(video_url)

        model_profile = self._search_json(
            r"var\s+MODEL_PROFILE\s*=", webpage, "model profile", video_id,
            fatal=False) or {}
        video_uploader = self._html_search_regex(
            r'(?s)From:&nbsp;.+?<(?:a\b[^>]+\bhref=["\']/(?:(?:user|channel)s|model|pornstar)/|span\b[^>]+\bclass=["\']username)[^>]+>(.+?)<',
            webpage, "uploader", default=None) or model_profile.get("username")

        def extract_vote_count(kind, name):
            return self._extract_count(
                (rf'<span[^>]+\bclass="votes{kind}"[^>]*>([\d,\.]+)</span>',
                 rf'<span[^>]+\bclass=["\']votes{kind}["\'][^>]*\bdata-rating=["\'](\d+)'),
                webpage, name)

        view_count = self._extract_count(
            r'<span class="count">([\d,\.]+)</span> [Vv]iews', webpage, "view")
        like_count = extract_vote_count("Up", "like")
        dislike_count = extract_vote_count("Down", "dislike")
        comment_count = self._extract_count(
            r"All Comments\s*<span>\(([\d,.]+)\)", webpage, "comment")

        info = self._search_json_ld(webpage, video_id, default={})
        # The JSON-LD description is irrelevant boilerplate.
        info["description"] = None

        return merge_dicts({
            "id": video_id,
            "uploader": video_uploader,
            "uploader_id": remove_start(
                model_profile.get("modelProfileLink"), "/model/"),
            "upload_date": upload_date,
            "title": title,
            "thumbnail": thumbnail,
            "duration": duration,
            "view_count": view_count,
            "like_count": like_count,
            "dislike_count": dislike_count,
            "comment_count": comment_count,
            "formats": formats,
            "age_limit": 18,
            **traverse_obj(webpage, {
                "tags": (
                    {find_elements(attr="data-label", value="tag")},
                    ..., {clean_html}),
                "categories": (
                    {find_elements(attr="data-label", value="category")},
                    ..., {clean_html}),
                "cast": (
                    {find_elements(attr="data-label", value="pornstar")},
                    ..., {clean_html}),
            }),
            "subtitles": subtitles,
            "http_headers": self._get_headers(host),
        }, info)

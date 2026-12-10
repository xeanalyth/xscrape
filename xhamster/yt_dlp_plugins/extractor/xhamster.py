"""Local yt-dlp extractor for xhamster.com.

The bundled extractor asks yt-dlp's HTTP client to impersonate Chrome. When no
impersonation target is installed (no ``curl_cffi``), xhamster serves a desktop
page with ``xplayerSettings: null`` and yt-dlp reports "No video formats found".

This plugin fetches the desktop page without impersonation for metadata, then
falls back to the mobile page, whose ``window.initials.xplayerSettings`` still
contains the encrypted HLS sources. The URLs use the same cipher and are
deciphered with the bundled extractor's helpers.
"""

import base64
import json
import re
from urllib.parse import quote_plus, urlsplit, urlunsplit

from yt_dlp.extractor.xhamster import XHamsterIE as _BuiltinXHamsterIE
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    join_nonempty,
    str_or_none,
    try_get,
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

IGNORED_TAGS = {
    "4k porn",
    "hd videos",
    "in english",
    "the handy",
    "vr",
}

# The page often only exposes the signed ``s(w:16,h:9)`` crop. Anything below
# this width is treated as a placeholder worth upgrading.
MIN_THUMBNAIL_WIDTH = 640

# xhaccess.com serves the same catalogue but is not in the bundled extractor's
# domain regex.
_DOMAINS = rf"(?:{_BuiltinXHamsterIE._DOMAINS}|xhaccess\.com)"


def _obj(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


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


def _initials(webpage):
    """Return the JSON object assigned to ``window.initials``."""
    match = re.search(r"window\.initials\s*=\s*", webpage)
    if not match:
        return {}

    text = webpage[match.end():]
    depth = 0
    in_string = False
    escaped = False
    end = None
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        else:
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break

    if end is None:
        return {}
    try:
        data = json.loads(text[:end])
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _video_parts(initials):
    video = _obj(initials.get("videoModel"))
    entity = _obj(initials.get("videoEntity"))
    player = _obj(initials.get("xplayerSettings"))
    player_info = _obj(player.get("videoInfo"))
    nested_info = _obj(player_info.get("videoInfo"))
    if nested_info:
        player_info = nested_info
    tags = _list(_obj(initials.get("videoTagsComponent")).get("tags"))
    return video, entity, player, player_info, tags


def _tag_entries(tags):
    return [item for item in tags if isinstance(item, dict)]


def _category_tags(tags):
    names = []
    for item in _tag_entries(tags):
        if not (item.get("isCategory") or item.get("isTag")):
            continue
        name = str(item.get("name") or "").strip()
        if name and name.casefold() not in IGNORED_TAGS:
            names.append(name)
    return _dedupe(names)


def _cast_names(tags, entity):
    names = [
        item.get("name")
        for item in _tag_entries(tags)
        if item.get("isPornstar")
    ]
    for model in _list(entity.get("pornstarModels")):
        if isinstance(model, dict) and model.get("type") == "pornstar":
            names.append(model.get("name"))
    return _dedupe(names)


def _height(value):
    match = re.match(r"^(\d+)[pP]", str(value or ""))
    return int(match.group(1)) if match else None


def _image_width(url):
    if not url:
        return -1
    match = re.search(r"s\(w:(\d+),h:(\d+)\)", str(url))
    if match:
        return int(match.group(1))
    match = re.search(r"/(\d{1,4})x(\d{1,4})\.", str(url))
    if match:
        return int(match.group(1))
    return 10000


def _best_image(*values):
    urls = []

    def collect(value):
        if isinstance(value, str):
            if value:
                urls.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    for value in values:
        collect(value)
    return max(urls, key=_image_width) if urls else None


def _thumbnail_from_initials(initials):
    poster = _obj(_obj(initials.get("xplayerPluginSettings")).get("poster"))
    controls_video = _obj(_obj(initials.get("videoControlsBlock")).get("video"))
    page_info = _obj(_obj(initials.get("videoPageComponent")).get("videoInfo"))
    return _best_image(
        try_get(initials, lambda x: x["videoEntity"]["thumbBig"]),
        try_get(initials, lambda x: x["videoEntity"]["thumbs"]),
        try_get(initials, lambda x: x["videoEntity"]["previewThumbURL"]),
        try_get(initials, lambda x: x["videoModel"]["thumbURL"]),
        try_get(initials, lambda x: x["videoModel"]["previewThumbURL"]),
        try_get(initials, lambda x: x["xplayerSettings"]["videoInfo"]["thumbUrl"]),
        poster.get("url"),
        controls_video.get("thumbBig"),
        controls_video.get("thumbs"),
        page_info.get("thumbBig"),
        page_info.get("thumbs"),
    )


def _mobj_group(mobj, name):
    """Return a named group, or None when the active regex omitted it."""
    return mobj.group(name) if name in mobj.groupdict() else None


# xHamster replaced its hex source ciphertext with a base64 variant in late
# 2026. The URL strings are encrypted with a key table shipped in the player
# bundle. These values come from ``xh-shared/js/<rev>.xplayer.js``; the bundle
# is scanned for a newer table when decryption fails, so a site deploy only
# costs one extra request rather than breaking extraction.
_DEFAULT_CIPHER_KEY = {
    "id": 1,
    "key": 1237489019,
    "table": (
        "mK5kEwoGMevnTQcqLdYz-jt394J6xy_10hSIPAROBW8lCUrZiHVDp2gNufsbX7aF"
    ),
    "order": [4, 5, 1, 0, 2, 3],
}

# Ordered exactly like the decoder's lookup string in the player bundle.
_CIPHER_ALPHABET = (
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789+/"
)
_STANDARD_ALPHABET = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
)

# Keep our own copy: upstream may rename or drop the bundled constant when it
# fixes the new ciphertext format.
_LEGACY_HEX_RE = r"[0-9a-fA-F]{12,}"


def _u32(value):
    return value & 0xFFFFFFFF


def _imul(left, right):
    return (left * right) & 0xFFFFFFFF


def _rol32(value, shift):
    shift &= 31
    if not shift:
        return _u32(value)
    return _u32((value << shift) | (value >> (32 - shift)))


def _cipher_stream(algo, seed):
    """Yield the next keystream byte and updated seed for one algorithm."""
    seed = _u32(seed)
    if algo == 0:
        seed = _u32(seed + 0x8164D35D)
        value = _imul(seed ^ (seed >> 15), 0x37C82373)
        mixed = _imul(value ^ (value >> 13), 0xA4955D1)
        return seed, (mixed ^ (mixed >> 16)) & 0xFF
    if algo == 1:
        seed = _u32(_imul(seed, 0xC2569A5D) + 0x299B133)
        return seed, ((seed ^ (seed >> 17)) >> ((seed >> 28) + 8)) & 0xFF
    if algo == 2:
        seed = _u32(seed + 0x697D0BB7)
        value = seed ^ _u32(seed << 7)
        return seed, (_imul(value ^ (value >> 11), 0xFB43A483) >> 19) & 0xFF
    if algo == 3:
        seed = _u32(seed + 0xE5939839)
        value = _u32((_rol32(seed, 11) ^ seed) + 0x2965C351)
        return seed, (_imul(value ^ (value >> 12), 0x228CE65) >> 21) & 0xFF
    if algo == 4:
        seed = _u32(_imul(seed, 0xAADAD1E9) + 0xEC5E86A1)
        rotated = _rol32(_u32(seed ^ (seed >> 13)), 32 - (seed >> 27))
        return seed, rotated & 0xFF
    seed = _u32(seed + 0xA645B893)
    value = _imul(seed, 0x6A077C9D)
    mixed = _imul(value ^ (value >> 16), 0xD6EA4269)
    return seed, (
        (_u32((mixed ^ (mixed >> 12)) + (seed >> 7)) >> 8) & 0xFF
    )


def _b64decode(text, alphabet):
    """Decode base64 that uses a custom character order."""
    if not text or len(text) % 4 == 1:
        return None
    try:
        translated = text.translate(
            str.maketrans(alphabet, _STANDARD_ALPHABET))
        return base64.b64decode(translated + "=" * (-len(translated) % 4))
    except (TypeError, ValueError):
        return None


def _decipher_ciphertext(ciphertext, key):
    """Decrypt a player source string, returning None if the key is wrong."""
    if not isinstance(ciphertext, str) or not isinstance(key, dict):
        return None
    table = key.get("table")
    order = key.get("order")
    key_value = key.get("key")
    if (not isinstance(table, str) or len(table) < 64
            or not isinstance(order, list) or not order
            or not isinstance(key_value, int)):
        return None

    data = _b64decode(ciphertext, table)
    if not data or len(data) < 5:
        return None

    length = len(data) - 4
    seed = (
        data[length]
        | (data[length + 1] << 8)
        | (data[length + 2] << 16)
        | (data[length + 3] << 24)
    ) ^ _u32(key_value)
    algo = order[(_imul(seed, 0xE8980BA3) >> 16) % len(order)]

    plain = bytearray()
    state = _u32(seed + key_value)
    for index in range(length):
        state, mask = _cipher_stream(algo, state)
        plain.append(data[index] ^ mask)

    payload, checksum = plain[:-1], plain[-1]
    if not all(32 <= byte <= 126 for byte in payload):
        return None
    check = key_value
    for byte in payload:
        check = _imul(check ^ byte, 0x7B18FB91)
    if (_u32(check) >> 24) != checksum:
        return None
    return payload.decode("latin-1")


def _cipher_key_from_player_js(source):
    """Find the key material embedded in an xplayer JS bundle."""
    for match in re.finditer(r'"([A-Za-z0-9+/=_-]{40,})"', source or ""):
        raw = _b64decode(match.group(1), _CIPHER_ALPHABET)
        if not raw:
            continue
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if not isinstance(value, dict):
            continue
        table = value.get("table")
        order = value.get("order")
        if (isinstance(table, str) and len(table) == 64
                and isinstance(order, list) and order
                and isinstance(value.get("key"), int)):
            return value
    return None


# yt-dlp dropped hex ciphertext support in 2026.12.09 when it moved to the
# base64 scheme, but xHamster still serves hex sources on some older pages and
# embedded players. Keep the pre-2026.12.09 algorithm locally: the first byte is
# the algorithm id, bytes 1-4 are a little-endian signed seed and the rest is
# XORed with the keystream.
def _legacy_cipher_stream(algo, seed):
    """Return the next (seed, keystream byte) for the legacy hex ciphertext."""
    seed = _u32(seed)
    if algo == 1:
        state = _u32(seed * 1664525 + 1013904223)
        value = state
    elif algo == 2:
        state = _u32(seed ^ (seed << 13))
        value = _u32(state ^ (state >> 17))
        value = _u32(value ^ (value << 5))
    elif algo == 3:
        state = _u32(seed + 0x9E3779B9)
        value = _u32(state ^ (state >> 16))
        value = _u32(value * 0x85EBCA77)
        value = _u32(value ^ (value >> 13))
        value = _u32(value * 0xC2B2AE3D)
        value = _u32(value ^ (value >> 16))
    elif algo == 4:
        state = _u32(seed + 0x6D2B79F5)
        value = _u32((state << 7) | (state >> 25))
        value = _u32(value + 0x9E3779B9)
        value = _u32(value ^ (value >> 11))
        value = _u32(value * 0x27D4EB2D)
    elif algo == 5:
        state = _u32(seed ^ (seed << 7))
        value = _u32(state ^ (state >> 9))
        value = _u32(value ^ (value << 8))
        value = _u32(value + 0xA5A5A5A5)
    elif algo == 6:
        state = _u32(seed * 0x2C9277B5 + 0xAC564B05)
        value = _u32(state ^ (state >> 18))
        value = _u32(value >> ((state >> 27) & 31))
    elif algo == 7:
        state = _u32(seed + 0x9E3779B9)
        value = _u32(state ^ (state << 5))
        value = _u32(value * 0x7FEB352D)
        value = _u32(value ^ (value >> 15))
        value = _u32(value * 0x846CA68B)
    else:
        return None
    return state, value & 0xFF


def _decipher_legacy_hex(hex_string):
    """Decrypt the pre-2026 hex ciphertext, or None for an unknown algorithm."""
    try:
        data = bytes.fromhex(hex_string)
    except ValueError:
        return None
    if len(data) < 6:
        return None
    seed = int.from_bytes(data[1:5], byteorder="little", signed=True)
    plain = bytearray()
    for byte in data[5:]:
        result = _legacy_cipher_stream(data[0], seed)
        if result is None:
            return None
        seed, mask = result
        plain.append(byte ^ mask)
    return plain.decode("latin-1")


class XHamsterIE(_BuiltinXHamsterIE, plugin_name="local"):
    _VALID_URL = rf"""(?x)
                    https?://
                        (?:[^/?#]+\.)?{_DOMAINS}/
                        (?:
                            movies/(?P<id>[\dA-Za-z]+)/(?P<display_id>[^/]*)\.html|
                            videos/(?P<display_id_2>[^/]*)-(?P<id_2>[\dA-Za-z]+)|
                            videos/(?P<id_3>[\dA-Za-z]+)(?:[/?#]|$)
                        )
                    """
    _TESTS = [{
        "url": "https://xhamster.com/videos/femaleagent-shy-beauty-takes-the-bait-1509445",
        "info_dict": {
            "id": "1509445",
            "ext": "mp4",
            "title": "FemaleAgent Shy beauty takes the bait",
            "age_limit": 18,
        },
        "params": {"skip_download": "m3u8"},
    }, {
        "url": "https://xhamster.com/videos/big-assed-stepmother-gets-fucked-by-her-big-dick-stepson-without-being-seen-horny-husband-xhk05R6",
        "only_matching": True,
    }]

    _cipher_key = _DEFAULT_CIPHER_KEY

    def _fixup_formats(self, formats):
        # Newer yt-dlp uses this helper to label HLS codecs. Keep a local
        # fallback so the plugin also works with releases that predate it.
        handler = getattr(super(), "_fixup_formats", None)
        if handler:
            return handler(formats)
        for entry in formats:
            if entry.get("vcodec"):
                continue
            for vcodec in ("av1", "h264"):
                if any(
                        f".{vcodec}." in value
                        for value in (entry.get("url"), entry.get("manifest_url") or "")):
                    entry["vcodec"] = vcodec
                    break
        return formats

    def _decipher_format_url(self, format_url, format_id):
        # Handle every ciphertext shape locally: newer yt-dlp only understands
        # the base64 variant and raises on the legacy hex strings.
        if not isinstance(format_url, str):
            return None
        if re.fullmatch(_LEGACY_HEX_RE, format_url):
            return _decipher_legacy_hex(format_url)
        parsed = urlsplit(format_url) if url_or_none(format_url) else None
        if parsed is not None:
            match = re.match(
                rf"^/(?P<hex>{_LEGACY_HEX_RE})(?P<rest>[/,].+)$", parsed.path)
            if match:
                deciphered = _decipher_legacy_hex(match.group("hex"))
                if deciphered:
                    rest = match.group("rest")
                    return urlunsplit(
                        (parsed.scheme, parsed.netloc, f"/{deciphered}{rest}",
                         parsed.query, parsed.fragment))
        if re.fullmatch(r"[0-9a-fA-F]+", format_url):
            # Short dummy ciphertext for formats that have no source URL.
            return None
        deciphered = _decipher_ciphertext(format_url, self._cipher_key)
        if deciphered:
            return deciphered
        return None

    def _discover_cipher_key(self, webpage, video_id):
        """Fetch the player bundle and look for a newer cipher table."""
        match = re.search(
            r'<script[^>]+src="([^"]*xplayer[^"]*\.js[^"]*)"', webpage)
        if not match:
            return None
        script_url = match.group(1)
        if script_url.startswith("//"):
            script_url = "https:" + script_url
        elif script_url.startswith("/"):
            script_url = "https://xhamster.com" + script_url
        source = self._download_webpage(
            script_url, video_id, note="Downloading player bundle",
            fatal=False)
        return _cipher_key_from_player_js(source)

    def _iter_source_formats(self, sources, prefix=""):
        """Yield (format_id, source_dict) for encrypted player sources."""
        for key, value in _obj(sources).items():
            if key == "download":
                continue
            yield from self._iter_source_node(value, join_nonempty(prefix, key))

    def _iter_source_node(self, node, prefix):
        if isinstance(node, list):
            for item in node:
                yield from self._iter_source_node(item, prefix)
            return
        if not isinstance(node, dict):
            return
        if "url" in node or "fallback" in node:
            quality = node.get("quality") or node.get("label")
            format_id = join_nonempty(prefix, str_or_none(quality))
            yield format_id, node
            return
        for key, value in node.items():
            if key == "download":
                continue
            yield from self._iter_source_node(value, join_nonempty(prefix, key))

    def _extract_formats(self, initials, video_id, referer):
        sources = try_get(initials, lambda x: x["xplayerSettings"]["sources"], dict)
        if not sources:
            return []

        hls_formats = []
        http_formats = []
        seen_hls = set()
        seen_http = set()

        for format_id, entry in self._iter_source_formats(sources):
            quality = str_or_none(entry.get("quality") or entry.get("label")) or ""
            for key in ("url", "fallback"):
                ciphertext = entry.get(key)
                if not ciphertext:
                    continue
                format_url = self._decipher_format_url(ciphertext, format_id)
                if not format_url:
                    continue
                ext = determine_ext(format_url, "mp4")
                if ext == "m3u8" or ".m3u8" in format_url:
                    if format_url in seen_hls:
                        break
                    parsed = self._extract_m3u8_formats(
                        format_url, video_id, "mp4",
                        entry_protocol="m3u8_native", m3u8_id=format_id,
                        fatal=False,
                    )
                    if parsed:
                        seen_hls.add(format_url)
                        for fmt in parsed:
                            fmt.setdefault("http_headers", {})["Referer"] = referer
                        hls_formats.extend(parsed)
                        break
                    continue

                if format_url in seen_http:
                    break
                seen_http.add(format_url)
                http_formats.append({
                    "format_id": format_id,
                    "url": format_url,
                    "ext": ext,
                    "height": _height(quality),
                    "http_headers": {"Referer": referer},
                    # HTTP streams currently return "Wrong key" even with a
                    # correctly deciphered URL; use HLS when it is available.
                    "__needs_testing": True,
                })
                break

        return hls_formats or http_formats

    def _search_thumbnail(self, title, video_id, search_base, current):
        """Look up the video in site search for a larger still.

        Some pages only publish the signed ``s(w:16,h:9)`` crop, while the
        search listing usually carries a 1280x720 ``imageURL`` for the same
        video. Match on the result id (or its page URL) so we never pick a
        neighbouring video's image.
        """
        query = " ".join(str(title or "").split())
        if not query:
            return None

        current_width = _image_width(current)
        search_url = f"{search_base}/search/{quote_plus(query)}"
        for user_agent in (DESKTOP_UA, MOBILE_UA):
            webpage = self._download_webpage(
                search_url, video_id,
                note="Downloading search results to find a larger thumbnail",
                headers={"User-Agent": user_agent},
                fatal=False,
            )
            if not webpage:
                continue

            props = try_get(
                _initials(webpage),
                lambda x: x["searchResult"]["videoThumbProps"], list) or []
            found = False
            for item in props:
                if not isinstance(item, dict):
                    continue
                item_id = str_or_none(item.get("id"))
                page_url = str(item.get("pageURL") or "")
                if item_id:
                    matched = item_id == video_id or (
                        video_id and not video_id.isdigit()
                        and video_id in page_url)
                else:
                    matched = bool(video_id) and video_id in page_url
                if not matched:
                    continue
                found = True
                image = _best_image(
                    item.get("imageURL"),
                    item.get("thumbURL"),
                    item.get("previewThumbURL"),
                )
                if _image_width(image) > current_width:
                    return image
            if found:
                break
        return None

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = (
            _mobj_group(mobj, "id")
            or _mobj_group(mobj, "id_2")
            or _mobj_group(mobj, "id_3")
        )
        display_id = (
            _mobj_group(mobj, "display_id")
            or _mobj_group(mobj, "display_id_2")
            or _mobj_group(mobj, "id_3")
        )

        self._cipher_key = _DEFAULT_CIPHER_KEY
        desktop_url = re.sub(r"^(https?://(?:.+?\.)?)m\.", r"\1", url)
        webpage, urlh = self._download_webpage_handle(
            desktop_url, video_id, headers={"User-Agent": DESKTOP_UA})
        initials = _initials(webpage)
        mobile_initials = {}
        desktop_thumbnail = _thumbnail_from_initials(initials)

        formats = self._extract_formats(initials, video_id, urlh.url)
        if not formats:
            cipher_key = self._discover_cipher_key(webpage, video_id)
            if cipher_key and cipher_key != self._cipher_key:
                self._cipher_key = cipher_key
                formats = self._extract_formats(initials, video_id, urlh.url)

        # Even when the desktop page yields formats, it may only expose the
        # signed 16:9 thumbnail crop. Fetch the mobile page for its larger
        # player image (and for formats when the desktop had none).
        if (not formats
                or _image_width(desktop_thumbnail) < MIN_THUMBNAIL_WIDTH):
            mobile_webpage, mobile_urlh = self._download_webpage_handle(
                desktop_url, video_id, headers={"User-Agent": MOBILE_UA})
            mobile_initials = _initials(mobile_webpage)
            mobile_formats = self._extract_formats(
                mobile_initials, video_id, mobile_urlh.url)
            if not formats:
                formats = mobile_formats

            if not _obj(initials.get("videoModel")) and _obj(
                    mobile_initials.get("videoModel")):
                initials = mobile_initials
            else:
                for key in ("videoEntity", "videoTagsComponent", "videoModel"):
                    if not initials.get(key) and mobile_initials.get(key):
                        initials[key] = mobile_initials[key]

        if not formats:
            # Distinguish a blocked/age-gated page (no player data at all) from
            # a player change (sources present but no URL deciphered). Both
            # reach the same generic yt-dlp error, so spell out the likely
            # cause here for easier triage.
            has_sources = any((
                try_get(initials, lambda x: x["xplayerSettings"]["sources"], dict),
                try_get(
                    mobile_initials, lambda x: x["xplayerSettings"]["sources"],
                    dict),
            ))
            if has_sources:
                detail = (
                    "the player source URLs could not be decrypted; xhamster "
                    "may have rotated its cipher key")
            else:
                detail = (
                    "xhamster returned no player data, usually an "
                    "age-verification page or a temporary rate-limit block; "
                    "try a different proxy or region")
            raise ExtractorError(
                f"No video formats found; {detail}.", expected=True)

        video, entity, _player, player_info, tags = _video_parts(initials)

        title = (
            entity.get("title")
            or video.get("titleLocalized")
            or video.get("title")
            or player_info.get("title")
        )
        if not title:
            raise ExtractorError("Could not find scene title", expected=True)

        thumbnail = _best_image(
            _thumbnail_from_initials(initials),
            _thumbnail_from_initials(mobile_initials),
        )
        # The video page can only publish the tiny 16:9 crop; the search
        # listing normally exposes a 1280x720 still for the same video.
        if _image_width(thumbnail) < MIN_THUMBNAIL_WIDTH:
            parsed = urlsplit(desktop_url)
            upgraded = self._search_thumbnail(
                title, video_id, f"{parsed.scheme}://{parsed.netloc}",
                thumbnail)
            if upgraded:
                thumbnail = upgraded

        category_names = _category_tags(tags)
        cast_names = _cast_names(tags, entity)
        channel = _obj(video.get("channelModel"))
        author = _obj(video.get("author"))
        author_url = url_or_none(author.get("pageURL"))
        timestamp = (
            int_or_none(video.get("created"))
            or int_or_none(entity.get("created"))
        )
        age_limit = self._rta_search(webpage)

        return {
            "id": video_id,
            "display_id": (
                display_id
                or str_or_none(video.get("idHashSlug"))
                or str_or_none(player_info.get("idHash"))
            ),
            "title": title,
            "description": (
                entity.get("description")
                or video.get("description")
                or None
            ),
            "timestamp": timestamp,
            "uploader": try_get(video, lambda x: x["author"]["name"], str),
            "uploader_url": author_url,
            "uploader_id": author_url.split("/")[-1] if author_url else None,
            "channel": channel.get("channelName") or None,
            "channel_url": url_or_none(channel.get("channelURL")),
            "channel_id": str_or_none(channel.get("id")),
            "thumbnail": thumbnail,
            "duration": int_or_none(
                entity.get("duration")
                or video.get("duration")
                or player_info.get("duration")
            ),
            "view_count": int_or_none(
                entity.get("views")
                or video.get("views")
                or player_info.get("views")
            ),
            "like_count": int_or_none(try_get(
                entity, lambda x: x["rating"]["likes"], int)),
            "dislike_count": int_or_none(try_get(
                entity, lambda x: x["rating"]["dislikes"], int)),
            "comment_count": int_or_none(
                entity.get("commentsCount") or video.get("comments")
            ),
            "age_limit": age_limit if age_limit is not None else 18,
            "cast": cast_names,
            "categories": category_names,
            "tags": category_names,
            "webpage_url": (
                video.get("pageURL")
                or player_info.get("url")
                or url
            ),
            "formats": self._fixup_formats(formats),
            "_format_sort_fields": ("res", "proto:m3u8", "tbr"),
        }


class XHamsterMirrorIE(XHamsterIE):
    """Handle mirrors missing from the bundled extractor's domain regex.

    yt-dlp only consults a plugin override after the bundled ``XHamsterIE``
    regex matches, so a mirror such as ``xhaccess.com`` needs a sibling
    extractor rather than only an extra branch in ``_DOMAINS``.
    """

    PLUGIN_NAME = None
    IE_NAME = "xHamster (mirror)"
    _TESTS = []
    _VALID_URL = rf"""(?x)
                    https?://
                        (?:[^/?#]+\.)?xhaccess\.com/
                        (?:
                            movies/(?P<id>[\dA-Za-z]+)/(?P<display_id>[^/]*)\.html|
                            videos/(?P<display_id_2>[^/]*)-(?P<id_2>[\dA-Za-z]+)|
                            videos/(?P<id_3>[\dA-Za-z]+)(?:[/?#]|$)
                        )
                    """

    @classmethod
    def ie_key(cls):
        return "XHamsterMirror"


class XHamsterShortIE(XHamsterIE):
    """Handle share links such as https://xhamster.com/videos/xhBcJis.

    The bundled extractor's URL regex requires a slug before the id. yt-dlp's
    lazy extractor table uses that same regex, so a plugin override of
    ``XHamsterIE`` cannot accept the shorter form; a separate extractor can.
    """

    PLUGIN_NAME = None
    IE_NAME = "xHamster (short)"

    @classmethod
    def ie_key(cls):
        # The parent plugin class stores a bound method that returns
        # "XHamster"; a distinct key is required or this extractor is dropped
        # from YoutubeDL's extractor table.
        return "XHamsterShort"

    _VALID_URL = rf"""(?x)
                    https?://
                        (?:[^/?#]+\.)?{_DOMAINS}/
                        videos/(?P<id_3>[\dA-Za-z]+)(?:[/?#]|$)
                    """
    _TESTS = []

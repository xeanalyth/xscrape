"""yt-dlp extractor plugins for KVS-based tube sites.

KVS (Kernel Video Sharing) powers a large number of adult tube sites. Most of
them expose the player configuration as a JavaScript ``flashvars`` object:

    var flashvars = {
        video_id: '3427437',
        video_title: '...',
        video_url: 'https://www.example.com/get_file/.../3427437.mp4/',
        video_url_text: '480p',
        video_alt_url: '..._720p.mp4/',
        video_alt_url_text: '720p HD',
        preview_url: '//cdn.example.com/.../preview.jpg',
        ...
    };

Some KVS sites (01tube, fuxxx, ...) hide the player configuration behind a
JSON API instead. ``_KvsTubeIE`` supports both modes:

* classic flashvars mode (default), used by the sites in this plugin;
* JSON API mode, enabled with ``_USE_JSON_API = True`` in a subclass.

The flashvars parser is deliberately tolerant. Recent KVS versions place
JavaScript expressions inside the object, for example::

    adv_pre_vast: '/orca/?r=1&keywords=' + current_keyword,

A plain JSON parse fails on that. The parser below keeps the scalar fields and
skips JavaScript expressions instead of rejecting the whole block.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/kvs
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/kvs/yt_dlp_plugins
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    parse_resolution,
    urljoin,
)

try:
    from yt_dlp_plugins.extractor._xscrape_flaresolverr import (
        request_with_session as _request_with_session_shared,
        solver_default_url as _solver_default_url_shared,
    )
except ImportError:  # repo tests load plugins via spec_from_file_location
    import sys as _sys
    from pathlib import Path as _Path
    _shared_plugins = (
        _Path(__file__).resolve().parents[3]
        / "hqporner" / "yt_dlp_plugins" / "extractor"
    )
    if str(_shared_plugins) not in _sys.path:
        _sys.path.insert(0, str(_shared_plugins))
    from _xscrape_flaresolverr import (  # type: ignore[no-redef]
        request_with_session as _request_with_session_shared,
        solver_default_url as _solver_default_url_shared,
    )


__all__ = [
    "BabesTubeIE", "PorntrexIE", "XozillaIE", "SexVidIE",
    "SleazyneasyIE", "PornGemIE", "RatXxxIE", "PornIdIE", "TrahKinoIE",
    "XxxiIE", "InxxxIE",
    "BDSMholeIE", "AnaldinIE", "XGroovyIE", "HdtubeIE", "GayXNowIE",
    "Gay0DayIE",
    "PornBimboIE", "PornoReinoIE", "FourKPornIE", "Love4PornIE",
    "CrazyPornIE", "OkXxxIE", "TeenPorn24IE", "XCafeIE", "PornkutIE",
]

# FlareSolverr is the only transport that clears the challenge on the two
# Cloudflare-gated sites.  The solver's browser ignores the proxy environment,
# so the resolved proxy is forwarded in the payload; the API call itself is
# always direct.
FLARESOLVERR_URL = (
    os.environ.get("KVS_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url_shared()
)
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("KVS_FLARESOLVERR_TIMEOUT_MS") or 45000)
FLARESOLVERR_SESSION = (
    os.environ.get("KVS_FLARESOLVERR_SESSION") or "kvs-ytdlp")
PROXY_ENV_VARS = (
    "KVS_PROXY", "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

# The player's custom base64 alphabet used by the JSON API mode: positions
# 0, 1, 2, 4 and 12 are the Cyrillic letters А, В, С, Е and М.
_B64_ALPHABET = (
    "\u0410\u0412\u0421D\u0415FGHIJKL\u041cNOPQRSTUVWXYZ"
    "abcdefghijklmnopqrstuvwxyz0123456789.,~"
)

# Some servers emit plain ASCII for the homoglyph positions.
_HOMOGLYPHS = str.maketrans(
    {
        "A": "\u0410",
        "B": "\u0412",
        "C": "\u0421",
        "E": "\u0415",
        "M": "\u041c",
    }
)

_SKIP = object()


def _decode_video_url(value):
    """Decode a JSON API ``video_url`` value (base164 + percent-decoding)."""
    if not value:
        return None

    text = str(value)
    if text.startswith(("http://", "https://", "//", "/")):
        return text

    cleaned = "".join(
        char for char in text.translate(_HOMOGLYPHS) if char in _B64_ALPHABET
    )
    if not cleaned:
        return None

    decoded = bytearray()
    for offset in range(0, len(cleaned), 4):
        chunk = cleaned[offset : offset + 4]
        values = [_B64_ALPHABET.index(char) for char in chunk]
        values += [64] * (4 - len(values))
        first, second, third, fourth = values

        decoded.append((first << 2 | second >> 4) & 0xFF)
        if third != 64:
            decoded.append(((second & 0x0F) << 4 | third >> 2) & 0xFF)
        if fourth != 64:
            decoded.append(((third & 0x03) << 6 | fourth) & 0xFF)

    return urllib.parse.unquote(decoded.decode("utf-8", "replace"))


def _kvs_get_license_token(license_code):
    license_code = str(license_code).replace("$", "")
    license_values = [int(char) for char in license_code]

    modlicense = license_code.replace("0", "1")
    center = len(modlicense) // 2
    fronthalf = int(modlicense[: center + 1])
    backhalf = int(modlicense[center:])
    modlicense = str(4 * abs(fronthalf - backhalf))[: center + 1]

    return [
        (license_values[index + offset] + current) % 10
        for index, current in enumerate(map(int, modlicense))
        for offset in range(4)
    ]


def _kvs_get_real_url(video_url, license_code):
    """Reverse the optional ``function/0/`` KVS URL obfuscation."""
    if not video_url.startswith("function/0/") or not license_code:
        return video_url

    try:
        parsed = urllib.parse.urlparse(video_url[len("function/0/") :])
        license_token = _kvs_get_license_token(license_code)
        urlparts = parsed.path.split("/")

        hash_length = 32
        hash_ = urlparts[3][:hash_length]
        indices = list(range(hash_length))

        accum = 0
        for src in reversed(range(hash_length)):
            accum += license_token[src]
            dest = (src + accum) % hash_length
            indices[src], indices[dest] = indices[dest], indices[src]

        urlparts[3] = "".join(
            hash_[index] for index in indices
        ) + urlparts[3][hash_length:]
        return urllib.parse.urlunparse(parsed._replace(path="/".join(urlparts)))
    except (IndexError, TypeError, ValueError):
        # An obfuscated URL we cannot decode is not useful, but do not let a
        # bad license_code break the rest of the page.
        return video_url


def _parse_duration(value):
    """Parse seconds, ``MM:SS``/``HH:MM:SS`` or ``33min 52sec`` text."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) or None

    text = str(value).strip()
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None

    iso = re.fullmatch(
        r"P?(?:(\d+(?:\.\d+)?)D)?"
        r"(?:T?(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = (
            float(part or 0) for part in iso.groups())
        return int(days * 86400 + hours * 3600 + minutes * 60 + seconds) or None

    if ":" in text:
        total = 0
        try:
            for part in text.split(":"):
                total = total * 60 + int(part.strip())
            return total or None
        except ValueError:
            pass

    units = {
        "h": 3600,
        "hr": 3600,
        "hrs": 3600,
        "hour": 3600,
        "hours": 3600,
        "m": 60,
        "min": 60,
        "mins": 60,
        "minute": 60,
        "minutes": 60,
        "s": 1,
        "sec": 1,
        "secs": 1,
        "second": 1,
        "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text,
        re.I,
    )
    if parts:
        total = sum(float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None
    return None


def _ld_video_object(webpage):
    """Return the first VideoObject anywhere in the page's JSON-LD."""
    for match in re.finditer(
        r'<script\b[^>]*\btype\s*=\s*'
        r'(?:["\']application/ld\+json["\']|application/ld\+json)[^>]*>'
        r"(.*?)</script>",
        webpage or "",
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        stack = [data]
        while stack:
            node = stack.pop(0)
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            if str(node.get("@type", "")).casefold() == "videoobject":
                return node
            stack.extend(node.values())
    return {}


def _upload_date(value):
    """Return ``YYYYMMDD`` from an absolute date, else ``None``.

    Relative strings such as ``5 hours ago`` are intentionally ignored: they
    cannot be converted to a stable date without knowing the page fetch time.
    """
    if not value:
        return None

    text = str(value)
    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if not match:
        match = re.search(r"\b(\d{4})(\d{2})(\d{2})\b", text)
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


def _clean_text(value):
    if value is None:
        return None
    return re.sub(r"\s+", " ", str(value)).strip() or None


def _match(text, pattern, flags=re.S | re.I):
    match = re.search(pattern, text or "", flags)
    return match.group(1) if match else None


def _split_list(value):
    """Normalize a comma-separated string, list or dict of names."""
    if isinstance(value, str):
        raw = re.split(r",", value)
    elif isinstance(value, dict):
        raw = list(value.values())
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []

    names = []
    seen = set()
    for item in raw:
        if isinstance(item, dict):
            item = item.get("title") or item.get("name")
        name = _clean_text(item)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            names.append(name)
    return names


def _first_value(mapping, keys):
    for key in keys:
        value = mapping.get(key)
        if value not in (None, ""):
            return value
    return None


def _absolute_url(base, value):
    """Join a URL, resolving KVS protocol-relative ``//cdn/...`` values.

    yt-dlp's ``urljoin`` intentionally leaves a protocol-relative path as-is,
    so prepend the base scheme first.
    """
    value = str(value).strip()
    if value.startswith("//"):
        scheme = urllib.parse.urlparse(base).scheme or "https"
        value = f"{scheme}:{value}"
    return urljoin(base, value)


# ---------------------------------------------------------------------------
# Tolerant flashvars parser
# ---------------------------------------------------------------------------


def _skip_js_string(text, index):
    quote = text[index]
    index += 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == quote:
            return index + 1
        index += 1
    return index


def _parse_js_string(text, index):
    quote = text[index]
    index += 1
    out = []
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            escaped = text[index + 1]
            replacements = {
                "n": "\n",
                "r": "\r",
                "t": "\t",
                "b": "\b",
                "f": "\f",
                "v": "\v",
                "0": "\0",
                "\n": "",
            }
            if escaped in replacements:
                out.append(replacements[escaped])
                index += 2
            elif escaped == "x" and index + 3 < len(text):
                try:
                    out.append(chr(int(text[index + 2 : index + 4], 16)))
                except ValueError:
                    out.append(escaped)
                index += 4
            elif escaped == "u" and index + 5 < len(text):
                try:
                    out.append(chr(int(text[index + 2 : index + 6], 16)))
                except ValueError:
                    out.append(escaped)
                index += 6
            else:
                out.append(escaped)
                index += 2
        elif char == quote:
            return "".join(out), index + 1
        else:
            out.append(char)
            index += 1
    return "".join(out), index


def _skip_ws(text, index):
    while index < len(text):
        if text[index].isspace():
            index += 1
        elif text.startswith("//", index):
            newline = text.find("\n", index + 2)
            if newline < 0:
                return len(text)
            index = newline + 1
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                return len(text)
            index = end + 2
        else:
            break
    return index


def _skip_expression(text, index):
    """Skip a JavaScript expression up to the next top-level comma/brace."""
    depth = 0
    while index < len(text):
        char = text[index]
        if char in "\"'":
            index = _skip_js_string(text, index)
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                return index
            depth -= 1
        elif char == "," and depth == 0:
            return index
        index += 1
    return index


def _parse_js_value(text, index):
    index = _skip_ws(text, index)
    if index >= len(text):
        return _SKIP, index

    char = text[index]
    if char in "\"'":
        value, index = _parse_js_string(text, index)
        after = _skip_ws(text, index)
        if after < len(text) and (
            text[after] in "+-*/%&|^?(["
            or text.startswith(("//", "/*"), after)
        ):
            return _SKIP, _skip_expression(text, after)
        return value, index

    if char in "[{":
        return _SKIP, _skip_expression(text, index)

    number = re.match(
        r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?",
        text[index:],
    )
    if number:
        raw = number.group(0)
        after = _skip_ws(text, index + len(raw))
        if after < len(text) and text[after] in "+-*/%&|^?([":
            return _SKIP, _skip_expression(text, after)
        try:
            value = int(raw) if re.fullmatch(r"-?\d+", raw) else float(raw)
        except ValueError:
            value = raw
        return value, index + len(raw)

    for literal, value in (("true", True), ("false", False), ("null", None)):
        if text.startswith(literal, index):
            after = index + len(literal)
            if after >= len(text) or not (
                text[after].isalnum() or text[after] in "_$"
            ):
                return value, after

    return _SKIP, _skip_expression(text, index)


def _parse_flashvars(block):
    """Parse a KVS flashvars object into a dict of scalar values.

    The input may include the surrounding ``{...}`` braces. Fields whose value
    is a JavaScript expression are skipped rather than treated as an error.
    """
    block = block.strip()
    if block.startswith("{") and block.endswith("}"):
        block = block[1:-1]

    data = {}
    index = 0
    length = len(block)
    while index < length:
        index = _skip_ws(block, index)
        if index >= length:
            break

        if block[index] in "\"'":
            key, index = _parse_js_string(block, index)
        else:
            key_match = re.match(r"[A-Za-z_$][\w$]*", block[index:])
            if not key_match:
                index = _skip_expression(block, index)
                if index < length and block[index] == ",":
                    index += 1
                continue
            key = key_match.group(0)
            index += len(key)

        index = _skip_ws(block, index)
        if index >= length or block[index] != ":":
            index = _skip_expression(block, index)
            if index < length and block[index] == ",":
                index += 1
            continue

        value, index = _parse_js_value(block, index + 1)
        if value is not _SKIP:
            data[key] = value

        index = _skip_ws(block, index)
        if index < length and block[index] == ",":
            index += 1
        elif index < length:
            index = _skip_expression(block, index)
            if index < length and block[index] == ",":
                index += 1

    return data


def _extract_balanced(text, start):
    """Return the ``{...}`` block starting at ``start``, strings respected."""
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char in "\"'":
            index = _skip_js_string(text, index)
            continue
        if text.startswith("//", index):
            newline = text.find("\n", index + 2)
            if newline < 0:
                return None
            index = newline + 1
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                return None
            index = end + 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
        index += 1
    return None


def _xcafe_flashvars(webpage, url):
    """Build a flashvars-like mapping from xCafe's microdata page."""
    video_id = (
        _clean_text(_first_value(
            {"id": _match(
                webpage, r'videoId\s*:\s*[\'"]([^\'"]+)')},
            ("id",),
        ))
        or _match(
            url, r'xcafe\.com/(?:embed/)?(\d+)')
        or ""
    )
    title = _clean_text(_match(
        webpage, r'<h1\b[^>]*\bitemprop="name"[^>]*>(.*?)</h1>'))
    if not title:
        title = _clean_text(_match(
            webpage,
            r'<meta\b[^>]*\bproperty="og:title"[^>]*\bcontent="([^"]*)"'))
    if not title:
        title = _clean_text(_match(
            webpage, r"<title\b[^>]*>(.*?)</title>"))

    video_url = _clean_text(_match(
        webpage,
        r'<source\b[^>]*\bid="video_source_1"[^>]*\bsrc="([^"]+)"',
    ))
    if not video_url:
        video_url = _clean_text(_match(
            webpage,
            r'<source\b[^>]*\bsrc="([^"]+)"',
        ))
    if not video_url:
        video_url = _clean_text(_match(
            webpage,
            r'<meta\b[^>]*\bitemprop="contentUrl"[^>]*\bcontent="([^"]+)"',
        ))

    def meta(prop):
        for tag in re.findall(r"<meta\b[^>]*>", webpage or "", re.I):
            if (re.search(
                    rf'\bitemprop\s*=\s*["\']{re.escape(prop)}["\']',
                    tag, re.I)):
                match = re.search(
                    r'\bcontent\s*=\s*["\']([^"\']*)["\']', tag, re.I)
                if match:
                    return _clean_text(match.group(1))
        return None

    categories = _clean_text(_match(
        webpage, r'video_categories_title\s*:\s*"([^"]*)"'))
    tags = _clean_text(_match(
        webpage, r'video_tags_title\s*:\s*"([^"]*)"'))
    models = []
    for match in re.finditer(
            r'(<a\b[^>]*\bitemprop="actor"[^>]*>)(.*?)</a>',
            webpage or "", re.S | re.I):
        inner = match.group(2)
        name = _clean_text(_match(
            inner,
            r'<meta\b[^>]*\bitemprop="name"[^>]*\bcontent="([^"]*)"'))
        if not name:
            name = _clean_text(re.sub(r"<[^>]+>", " ", inner))
        if name:
            models.append(name)

    data = {
        "video_id": video_id,
        "video_title": title,
        "video_url": video_url,
        "video_url_text": "source",
        "preview_url": _clean_text(_match(
            webpage,
            r'<meta\b[^>]*\bproperty="og:image"[^>]*\bcontent="([^"]*)"',
        )),
        "duration": meta("duration"),
        "video_date": meta("uploadDate"),
        "video_description": _clean_text(_match(
            webpage,
            r'<meta\b[^>]*\bname="description"[^>]*\bcontent="([^"]*)"',
        )),
        "video_categories": categories,
        "video_tags": tags,
        "video_models": ", ".join(models),
    }
    return {
        key: value for key, value in data.items()
        if value not in (None, "")
    }


def _okxxx_flashvars(webpage, url):
    """Build a flashvars-like mapping from OK.XXX's JSON-LD and sources."""
    data = _ld_video_object(webpage)
    video_id = (
        _match(str(data.get("embedUrl") or ""), r"/(?:video|embed)/(\d+)")
        or _match(url, r"/(?:video|embed)/(\d+)")
        or ""
    )
    title = _clean_text(data.get("name"))
    if not title:
        title = _clean_text(_match(
            webpage,
            r'<meta\b[^>]*\bproperty=["\']og:title["\'][^>]*'
            r'\bcontent=["\']([^"\']*)["\']',
        ))
    if not title:
        title = _clean_text(_match(
            webpage, r"<title\b[^>]*>(.*?)</title>"))

    sources = []
    by_url = {}
    for tag in re.findall(r"<source\b[^>]*>", webpage or "", re.S | re.I):
        src = _clean_text(_match(
            tag, r'\bsrc\s*=\s*["\']([^"\']+)["\']'))
        if not src or "get_file/" not in src:
            continue
        label = _clean_text(
            _match(tag, r'\blabel\s*=\s*["\']([^"\']*)["\']')
            or _match(tag, r'\btitle\s*=\s*["\']([^"\']*)["\']'))
        if label and label.casefold() == "auto":
            label = None
        if src in by_url:
            entry = by_url[src]
            if label and not entry["label"]:
                entry["label"] = label
            continue
        entry = {"url": src, "label": label}
        by_url[src] = entry
        sources.append(entry)

    if not sources:
        for match in re.finditer(
                r'["\'](https?://[^"\'\s]+/get_file/[^"\'\s]+\.mp4[^"\'\s]*)'
                r'["\']',
                webpage or ""):
            src = match.group(1)
            if src in by_url:
                continue
            entry = {"url": src, "label": None}
            by_url[src] = entry
            sources.append(entry)

    payload = {
        "video_id": video_id,
        "video_title": title,
        "preview_url": _clean_text(
            data.get("thumbnailUrl")
            or _match(
                webpage,
                r'<meta\b[^>]*\bproperty=["\']og:image["\'][^>]*'
                r'\bcontent=["\']([^"\']*)["\']',
            )
        ),
        "duration": (
            data.get("duration")
            or _match(
                webpage,
                r'<meta\b[^>]*\bproperty=["\']og:duration["\'][^>]*'
                r'\bcontent=["\']([^"\']*)["\']',
            )
        ),
        "video_date": data.get("uploadDate"),
        "postfix": ".mp4",
    }
    for index, source in enumerate(sources):
        key = (
            "video_url" if index == 0
            else "video_alt_url" if index == 1
            else f"video_alt_url{index}"
        )
        payload[key] = source["url"]
        if source["label"]:
            payload[f"{key}_text"] = source["label"]

    description = _clean_text(data.get("description"))
    if description and title and description.casefold() == title.casefold():
        description = None
    if description:
        payload["video_description"] = description

    tags = _split_list(data.get("keywords"))
    if tags:
        payload["video_tags"] = ", ".join(tags)

    actors = data.get("actor") or []
    if isinstance(actors, (str, dict)):
        actors = [actors]
    names = []
    for actor in actors:
        if isinstance(actor, dict):
            actor = actor.get("name")
        name = _clean_text(actor)
        if name and name.casefold() not in {item.casefold() for item in names}:
            names.append(name)
    if names:
        payload["video_models"] = ", ".join(names)

    return {
        key: value for key, value in payload.items()
        if value not in (None, "")
    }


def _find_flashvars(webpage):
    best = None
    best_score = -1

    def consider(block):
        nonlocal best, best_score
        if not block:
            return
        parsed = _parse_flashvars(block)
        if not parsed.get("video_url") and not parsed.get("video_id"):
            return
        score = sum(
            1 for key in parsed
            if re.fullmatch(r"video_(?:url|alt_url\d*)", str(key)))
        if score > best_score:
            best, best_score = parsed, score

    for match in re.finditer(
            r"(?s)\bvar\s+flashvars\s*=\s*\{|\bflashvars\s*=\s*\{",
            webpage):
        consider(_extract_balanced(webpage, match.end() - 1))

    if best is None:
        # Embed pages name the player config after a random token, for
        # example ``var t1f47d1c5e7 = { video_id: ... }``.
        for match in re.finditer(
                r"(?s)\bvar\s+[A-Za-z_$][\w$]*\s*=\s*\{", webpage):
            consider(_extract_balanced(webpage, match.end() - 1))
            if best is not None:
                break
    return best


def _looks_blocked(webpage):
    head = (webpage or "")[:40000]
    return bool(
        "data-pow=" in head
        or "shield-challenge.js" in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention denied|access denied)",
            head,
        )
        or "<title>Just a moment...</title>" in head
    )


def _solver_proxy(ie):
    proxy = ie.get_param("proxy")
    if proxy:
        return proxy
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _solver_page(url, proxy=None, timeout_ms=None):
    """Return the solved page HTML, or ``None`` when the solver is unavailable."""
    if not FLARESOLVERR_URL:
        return None
    timeout_ms = int(timeout_ms or FLARESOLVERR_TIMEOUT)
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": timeout_ms,
    }
    data = _request_with_session_shared(
        FLARESOLVERR_URL, payload, timeout_ms / 1000 + 10,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        return None
    if str(data.get("status") or "").casefold() != "ok":
        return None
    solution = data.get("solution") or {}
    body = solution.get("response")
    return str(body) if body else None


def _canonical_url(webpage, fallback):
    for tag in re.findall(r"<link\b[^>]*>", webpage, re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = re.search(
                r"\bhref\s*=\s*[\"']([^\"']+)[\"']", tag, re.I
            )
            if href:
                return _absolute_url(fallback, href.group(1))
    return fallback


# ---------------------------------------------------------------------------
# Extractor base
# ---------------------------------------------------------------------------


class _KvsTubeIE(InfoExtractor):
    _SITE = None
    _VALID_URL = None

    # Set to True for sites whose player configuration comes from
    # ``/api/json/video/...`` instead of a flashvars block.
    _USE_JSON_API = False
    _JSON_API_FALLBACK = False
    _VIDEO_PATH = "videos"

    # Optional site-specific page patterns. Both must expose a named group
    # called ``uploader``/``duration`` respectively.
    _UPLOADER_RE = None
    _DURATION_RE = None

    # OpenGraph descriptions that are just site boilerplate.
    _GENERIC_DESCRIPTIONS = frozenset()

    # Set to True for sites that answer every request with a Cloudflare
    # challenge.  The page is then fetched through FlareSolverr instead of
    # yt-dlp's own HTTP stack.
    _SOLVER = False

    def _fetch_page(self, url, video_id):
        if self._SOLVER:
            webpage = _solver_page(url, _solver_proxy(self))
            if webpage is not None and not _looks_blocked(webpage):
                return webpage
            raise ExtractorError(
                "Cloudflare did not clear and FlareSolverr is unavailable; "
                "set KVS_FLARESOLVERR_URL or FLARESOLVERR_URL",
                expected=True,
            )
        webpage = self._download_webpage(url, video_id)
        if _looks_blocked(webpage):
            solved = _solver_page(url, _solver_proxy(self))
            if solved is not None and not _looks_blocked(solved):
                return solved
            raise ExtractorError(
                "Cloudflare challenge. Use --cookies with cf_clearance, a "
                "residential proxy or a configured FlareSolverr.",
                expected=True,
            )
        return webpage

    # -- classic flashvars mode ------------------------------------------------

    def _real_extract(self, url):
        if self._USE_JSON_API:
            return self._extract_json_api(url)

        url_id = self._match_id(url)
        webpage = self._fetch_page(url, url_id)
        flashvars = _find_flashvars(webpage)
        if flashvars is None:
            if self._JSON_API_FALLBACK:
                return self._extract_json_api(url)
            raise ExtractorError(
                "Unable to extract flashvars from the video page",
                expected=True,
            )
        return self._extract_flashvars_info(url, url_id, webpage, flashvars)

    def _extract_flashvars_info(self, url, url_id, webpage, flashvars):
        video_id = str(flashvars.get("video_id") or url_id)
        webpage_url = _canonical_url(webpage, url)
        if self._SITE == "xxxi.porn":
            og_url = self._og_search_property(
                "url", webpage, default=None)
            if og_url:
                webpage_url = _absolute_url(webpage_url, og_url)

        title = _clean_text(flashvars.get("video_title"))
        if not title:
            title = self._og_search_title(webpage) or self._html_extract_title(
                webpage
            )
        title = title or f"Video {video_id}"

        formats = self._flashvars_formats(flashvars, webpage_url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found in flashvars",
                expected=True,
            )

        thumbnail = _clean_text(
            _first_value(
                flashvars,
                (
                    "preview_url",
                    "poster",
                    "poster_url",
                    "thumbnail",
                    "thumbnail_url",
                    "thumb",
                    "image_url",
                    "preview_url1",
                ),
            )
        )
        if not thumbnail:
            thumbnail = self._og_search_thumbnail(webpage)
        if thumbnail:
            thumbnail = _absolute_url(webpage_url, thumbnail)

        duration = _parse_duration(
            _first_value(flashvars, ("duration", "video_duration", "length"))
        )
        if not duration:
            duration = _parse_duration(
                self._html_search_meta(
                    ("video:duration", "og:video:duration"),
                    webpage,
                    default=None,
                )
            )
        if not duration:
            itemprop = re.search(
                r'itemprop="duration"\s+content="([^"]+)"', webpage, re.I)
            if itemprop:
                duration = _parse_duration(itemprop.group(1))
        if not duration and self._DURATION_RE:
            match = re.search(self._DURATION_RE, webpage, re.S | re.I)
            if match:
                groups = match.groupdict()
                duration = _parse_duration(
                    groups.get("duration")
                    or (match.group(1) if match.groups() else None)
                )

        upload_date = _upload_date(
            _first_value(
                flashvars, ("video_date", "date", "post_date", "release_date")
            )
        )
        if not upload_date:
            upload_date = _upload_date(
                self._html_search_meta(
                    ("video:release_date", "og:video:release_date"),
                    webpage,
                    default=None,
                )
            )
        if not upload_date:
            published = re.search(
                r'"(?:datePublished|uploadDate)"\s*:\s*"([^"]+)"', webpage
            )
            if published:
                upload_date = _upload_date(published.group(1))
        if not upload_date:
            itemprop = re.search(
                r'itemprop="(?:uploadDate|datePublished|dateCreated)"'
                r'\s+content="([^"]+)"', webpage, re.I)
            if itemprop:
                upload_date = _upload_date(itemprop.group(1))

        description = _clean_text(
            _first_value(flashvars, ("video_description", "description"))
        )
        if not description:
            description = _clean_text(
                self._og_search_description(webpage, default=None))
        if not description:
            description = _clean_text(
                self._html_search_meta("description", webpage, default=None)
            )
        if description and description.casefold() in self._GENERIC_DESCRIPTIONS:
            description = None
        if description and self._SITE == "sleazyneasy.com" and re.match(
                r"(?i)^watch\s.+?\s+porn movie at sleazyneasy", description):
            description = None
        if description and self._SITE == "xxxi.porn" and re.match(
                r"(?i)^porn video:\s", description):
            description = None
        if description and self._SITE == "inxxx.com":
            description = re.sub(
                r"(?is)\.?\s*video duration:.*$", "", description).strip() or None
            if description and description.casefold() == title.casefold():
                description = None
        if (description and self._SITE == "ok.xxx"
                and description.casefold() == title.casefold()):
            description = None
        if (description and self._SITE == "pornkut.com"
                and description.casefold() == title.casefold()):
            description = None

        categories = _split_list(
            _first_value(flashvars, ("video_categories", "categories"))
        )
        tags = _split_list(flashvars.get("video_tags"))
        if not tags and "video_tags" not in flashvars:
            tags = _split_list(
                self._html_search_meta("keywords", webpage, default=None)
            )

        cast = _split_list(flashvars.get("video_models"))
        if not cast:
            actor = self._og_search_property(
                "video:actor", webpage, default=None
            )
            cast = _split_list(actor)
        if self._SITE == "love4porn.com":
            # "Models" here is keyword spam; a real cast name never repeats a
            # category or tag verbatim.
            known = {name.casefold() for name in categories + tags}
            cast = [name for name in cast if name.casefold() not in known]

        uploader = None
        if self._UPLOADER_RE:
            match = re.search(self._UPLOADER_RE, webpage, re.S | re.I)
            if match:
                groups = match.groupdict()
                uploader = _clean_text(
                    groups.get("uploader")
                    or (match.group(1) if match.groups() else None)
                )

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }
        if thumbnail:
            info["thumbnail"] = thumbnail
        if duration:
            info["duration"] = duration
        if upload_date:
            info["upload_date"] = upload_date
        if description:
            info["description"] = description
        if categories:
            info["categories"] = categories
        if tags:
            info["tags"] = tags
        if cast:
            info["cast"] = cast
        if uploader:
            info["uploader"] = uploader
        return info

    def _flashvars_formats(self, flashvars, page_url):
        license_code = flashvars.get("license_code")
        url_keys = [
            key
            for key in flashvars
            if re.fullmatch(r"video_(?:url|alt_url\d*)", str(key))
        ]

        formats = []
        seen_urls = set()
        for key in url_keys:
            raw_url = flashvars.get(key)
            if not isinstance(raw_url, str) or not raw_url.strip():
                continue
            redirect = str(flashvars.get(f"{key}_redirect") or "").casefold()
            if redirect in {"1", "true", "yes"}:
                # KVS uses a redirect URL for an HD option that is handed to
                # the page player rather than a direct media file.
                continue

            raw_url = _kvs_get_real_url(raw_url.strip(), license_code)
            format_url = _absolute_url(page_url, raw_url)
            if not format_url.startswith(("http://", "https://")):
                continue
            if format_url in seen_urls:
                continue
            seen_urls.add(format_url)

            label = _clean_text(flashvars.get(f"{key}_text"))
            format_id = label
            if not format_id:
                resolution = parse_resolution(format_url)
                if resolution.get("height"):
                    format_id = f"{resolution['height']}p"
            format_id = format_id or key

            postfix = _clean_text(flashvars.get("postfix"))
            ext = determine_ext(postfix) if postfix else "unknown_video"
            if ext == "unknown_video":
                ext = determine_ext(format_url)
            if ext == "unknown_video":
                ext = "mp4"

            fmt = {
                "url": format_url,
                "format_id": format_id,
                "ext": ext,
                "http_headers": {"Referer": page_url},
            }
            resolution = parse_resolution(label) or parse_resolution(format_url)
            if resolution:
                fmt.update(resolution)
            if not fmt.get("height"):
                fmt.setdefault("quality", 1)
            formats.append(fmt)
        return formats

    # -- JSON API mode ---------------------------------------------------------

    def _extract_json_api(self, url):
        video_id = self._match_id(url)
        site = self._SITE
        base = f"https://{site}"

        try:
            video_id_int = int(video_id)
        except (TypeError, ValueError):
            raise ExtractorError(
                f"Invalid numeric video id: {video_id}", expected=True
            )

        bucket_m = (video_id_int // 1_000_000) * 1_000_000
        bucket_k = (video_id_int // 1_000) * 1_000

        data = self._download_json(
            f"{base}/api/json/video/86400/{bucket_m}/{bucket_k}/{video_id}.json",
            video_id,
            note="Downloading video metadata",
            headers={"Referer": f"{base}/"},
        )
        video = data.get("video") if isinstance(data, dict) else None
        if not isinstance(video, dict):
            raise ExtractorError(
                "Unable to extract video metadata", expected=True
            )

        directory = str(video.get("dir") or "").strip("/")
        page_url = (
            f"{base}/{self._VIDEO_PATH}/{video_id}/{directory}/"
            if directory
            else f"{base}/{self._VIDEO_PATH}/{video_id}/"
        )

        files = self._download_json(
            f"{base}/api/videofile.php?video_id={video_id}&lifetime=86400000",
            video_id,
            note="Downloading video file info",
            headers={"Referer": page_url},
        )
        if isinstance(files, dict):
            if files.get("error"):
                raise ExtractorError(
                    f"Site returned an error: {files['error']}",
                    expected=True,
                )
            files = files.get("files") or []

        formats = []
        for index, item in enumerate(files):
            if not isinstance(item, dict):
                continue

            decoded = _decode_video_url(item.get("video_url"))
            if not decoded:
                continue

            format_url = _absolute_url(f"{base}/", decoded)
            raw_format = str(item.get("format") or "").lstrip(".")
            ext = raw_format or determine_ext(format_url) or "mp4"
            format_id = ext if index == 0 else f"{ext}-{index}"

            fmt = {
                "url": format_url,
                "ext": ext,
                "format_id": format_id,
                "http_headers": {"Referer": page_url},
            }
            resolution = parse_resolution(
                str(video.get("file_dimensions") or "")
            )
            if resolution:
                fmt.update(resolution)
            formats.append(fmt)

        if not formats:
            raise ExtractorError(
                "No downloadable video files found", expected=True
            )

        channel = video.get("channel")
        uploader = None
        if isinstance(channel, dict):
            uploader = _clean_text(channel.get("title"))
            if uploader and uploader.casefold() == "get full video":
                uploader = None

        info = {
            "id": str(video_id),
            "title": _clean_text(video.get("title")) or f"Video {video_id}",
            "formats": formats,
            "age_limit": 18,
            "webpage_url": page_url,
        }
        thumbnail = _first_value(video, ("thumb", "thumbsrc"))
        if thumbnail:
            info["thumbnail"] = _absolute_url(page_url, str(thumbnail))
        if video.get("description"):
            info["description"] = _clean_text(video.get("description"))
        duration = _parse_duration(video.get("duration"))
        if duration:
            info["duration"] = duration
        upload_date = _upload_date(video.get("post_date"))
        if upload_date:
            info["upload_date"] = upload_date
        categories = _split_list(video.get("categories"))
        if categories:
            info["categories"] = categories
        tags = _split_list(video.get("tags"))
        if tags:
            info["tags"] = tags
        cast = _split_list(video.get("models"))
        if cast:
            info["cast"] = cast
        if uploader:
            info["uploader"] = uploader
        return info


# ---------------------------------------------------------------------------
# Site classes
# ---------------------------------------------------------------------------


class BabesTubeIE(_KvsTubeIE):
    _SITE = "babestube.com"
    _VALID_URL = (
        r"https?://(?:www\.)?babestube\.com/(?:videos|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.babestube.com/videos/290372/"
                "natalie-the-gorgeous-stepmom-can-t-resist-her-stepson-s-"
                "big-cock-in-anal-pov/"
            ),
            "info_dict": {
                "id": "290372",
                "title": (
                    "Natalie, the gorgeous stepmom, can't resist her "
                    "stepson's big cock in anal POV"
                ),
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.babestube.com/embed/290372",
            "only_matching": True,
        },
    ]


class PornGemIE(_KvsTubeIE):
    _SITE = "porngem.com"
    _VALID_URL = (
        r"https?://(?:www\.)?porngem\.com/"
        r"(?:videos/[^/?#]+-|embed/)(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.porngem.com/videos/"
                "stimulant-ultra-cutie-loves-xxx-bang-out-136764/"
            ),
            "info_dict": {
                "id": "136764",
                "title": "Stimulant ultra-cutie loves xxx bang-out",
                "ext": "mp4",
                "duration": 316,
                "upload_date": "20200226",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.porngem.com/embed/136764",
            "only_matching": True,
        },
    ]


class PorntrexIE(_KvsTubeIE):
    _SITE = "porntrex.com"
    _VALID_URL = (
        r"https?://(?:www\.)?porntrex\.com/(?:video|embed)/(?P<id>\d+)"
    )
    _UPLOADER_RE = (
        r"Published by\s*<div class=\"block-user\">\s*"
        r"<div class=\"username\">\s*<a[^>]*>(?P<uploader>[^<]+)</a>"
    )
    _DURATION_RE = (
        r"fa-clock-o[^>]*>\s*</i>\s*<em[^>]*>(?P<duration>[^<]+)</em>"
    )
    _TESTS = [
        {
            "url": (
                "https://www.porntrex.com/video/3427437/blonde-babe8"
            ),
            "info_dict": {
                "id": "3427437",
                "title": "blonde babe 6",
                "ext": "mp4",
                "duration": 2032,
                "age_limit": 18,
                "uploader": "EdwardPierce1999",
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://porntrex.com/embed/3427437",
            "only_matching": True,
        },
    ]


class XozillaIE(_KvsTubeIE):
    _SITE = "xozilla.com"
    _VALID_URL = (
        r"https?://(?:www\.)?xozilla\.com/(?:videos|embed)/(?P<id>\d+)"
    )
    _UPLOADER_RE = (
        r"Presented by:\s*<span>(?P<uploader>[^<]+)</span>"
    )
    _DURATION_RE = r"Duration:\s*<em>(?P<duration>[^<]+)</em>"
    _GENERIC_DESCRIPTIONS = frozenset(
        {"xozilla hd free porn videos and sex movies"}
    )
    _TESTS = [
        {
            "url": (
                "https://www.xozilla.com/videos/847306/"
                "realityjunkies-my-naughty-stepsister-2-scene-1-"
                "wake-up-call-1-gianna-gem/"
            ),
            "info_dict": {
                "id": "847306",
                "title": (
                    "RealityJunkies - My Naughty Stepsister 2 Scene 1 - "
                    "Wake Up Call! 1 - Gianna Gem"
                ),
                "ext": "mp4",
                "duration": 900,
                "age_limit": 18,
                "uploader": "RealityJunkies",
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://xozilla.com/embed/847306",
            "only_matching": True,
        },
    ]


class SexVidIE(_KvsTubeIE):
    _SITE = "sexvid.xxx"
    # SexVid uses slug-only URLs. The numeric video id lives in flashvars.
    # To cover a mirror from the same player family (rat.xxx, pornid.xxx,
    # hdtube.porn, zbporn.com) add its host to the alternation below.
    _VALID_URL = (
        r"https?://(?:www\.)?sexvid\.xxx/(?P<id>[^/?#]+?\.html)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.sexvid.xxx/"
                "hot-video-with-the-busty-arabian-porn-slut-"
                "mia-khalifa.html"
            ),
            "info_dict": {
                "id": "92390",
                "title": (
                    "Hot video with the busty Arabian porn slut "
                    "Mia Khalifa"
                ),
                "ext": "mp4",
                "duration": 424,
                "upload_date": "20250107",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://sexvid.xxx/"
                "hot-video-with-the-busty-arabian-porn-slut-"
                "mia-khalifa.html"
            ),
            "only_matching": True,
        },
    ]

class SleazyneasyIE(_KvsTubeIE):
    _SITE = "sleazyneasy.com"
    _VALID_URL = (
        r"https?://(?:www\.)?sleazyneasy\.com/(?:videos|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.sleazyneasy.com/videos/3287196/"
                "18-yo-red-headed-pervy-nurse-treats-her-elderly-patient-"
                "with-her-mouth-and-ass/"
            ),
            "info_dict": {
                "id": "3287196",
                "title": (
                    "18-yo Red-headed Pervy Nurse treats her Elderly "
                    "Patient with her Mouth and Ass"
                ),
                "ext": "mp4",
                "duration": 392,
                "upload_date": "20261023",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.sleazyneasy.com/embed/3287196",
            "only_matching": True,
        },
    ]

class RatXxxIE(_KvsTubeIE):
    _SITE = "rat.xxx"
    _VALID_URL = (
        r"https?://(?:www\.)?rat\.xxx/videos/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.rat.xxx/videos/52557/"
                "this-recording-of-indian-couple-fucking-spreads-online/"
            ),
            "info_dict": {
                "id": "52557",
                "title": (
                    "This recording of Indian couple fucking spreads online"
                ),
                "ext": "mp4",
                "duration": 296,
                "upload_date": "20260901",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

class PornIdIE(_KvsTubeIE):
    _SITE = "pornid.xxx"
    # Slug-only scene URLs; the numeric id comes from flashvars.
    _VALID_URL = (
        r"https?://(?:www\.)?pornid\.(?:xxx|tv)/"
        r"(?P<id>[^/?#]+\.html)(?:[?#].*)?$"
    )
    _UPLOADER_RE = (
        r'<div class="name">Channel:</div>\s*'
        r'<div class="values[^"]*">\s*<a\b[^>]*>(?P<uploader>.*?)</a>'
    )
    _TESTS = [
        {
            "url": (
                "https://www.pornid.xxx/"
                "rebecca-sonya-sweet-in-a-steamy-ffm-threesome-scene.html"
            ),
            "info_dict": {
                "id": "60629",
                "title": (
                    "Rebecca & Sonya Sweet in a steamy FFM threesome scene"
                ),
                "ext": "mp4",
                "duration": 481,
                "upload_date": "20220616",
                "age_limit": 18,
                "uploader": "The Art Porn",
                "cast": ["Anita Sparkle", "Sonya Sweet"],
            },
            "params": {"skip_download": True},
        },
    ]


class HdtubeIE(_KvsTubeIE):
    _SITE = "hdtube.porn"
    # Slug-only URLs; the numeric id comes from flashvars.
    _VALID_URL = (
        r"https?://(?:www\.)?hdtube\.porn/videos/(?P<id>[^/?#]+)"
    )
    _UPLOADER_RE = r"Channels:\s*<a\b[^>]*>(?P<uploader>.*?)</a>"
    _TESTS = [
        {
            "url": (
                "https://www.hdtube.porn/videos/"
                "too-many-black-cocks-to-count-fuck-this-petite-redhead/"
            ),
            "info_dict": {
                "id": "77184",
                "title": (
                    "Too many black cocks to count fuck this petite redhead"
                ),
                "ext": "mp4",
                "duration": 602,
                "upload_date": "20261016",
                "age_limit": 18,
                "uploader": "Blacked Raw",
            },
            "params": {"skip_download": True},
        },
    ]

class BDSMholeIE(_KvsTubeIE):
    _SITE = "bdsmhole.com"
    _VALID_URL = (
        r"https?://(?:www\.)?bdsmhole\.com/"
        r"(?:video/(?P<id>[^/?#]+)|embed/\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.bdsmhole.com/video/"
                "sisters-in-sexual-slavehood/"
            ),
            "info_dict": {
                "id": "11121",
                "title": "Sisters in Sexual Slavehood",
                "ext": "mp4",
                "duration": 4643,
                "upload_date": "20251118",
                "age_limit": 18,
                "uploader": "Families Tied",
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.bdsmhole.com/embed/11121",
            "only_matching": True,
        },
    ]

    @classmethod
    def _match_id(cls, url):
        match = re.search(r"/embed/(\d+)", url)
        if match:
            return match.group(1)
        return super()._match_id(url)

    def _extract_flashvars_info(self, url, url_id, webpage, flashvars):
        info = super()._extract_flashvars_info(
            url, url_id, webpage, flashvars)
        base = info.get("webpage_url") or url

        def datalist(title):
            return re.search(
                rf'<div class="datalist_title">\s*{re.escape(title)}\s*'
                r'</div>\s*<div class="datalist_content">(.*?)</div>',
                webpage, re.S | re.I)

        block = datalist("Pornstars")
        if block:
            cast = []
            for match in re.finditer(
                    r'<a\b[^>]*href="/pornstar/[^"]+"[^>]*>(.*?)</a>',
                    block.group(1), re.S | re.I):
                name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))
                if name:
                    cast.append(name)
            if cast:
                info["cast"] = list(dict.fromkeys(cast))

        studio = datalist("Channel")
        if studio:
            match = re.search(
                r'<a\b[^>]*href="([^"]*/studio/[^"]+)"[^>]*>(.*?)</a>',
                studio.group(1), re.S | re.I)
            if match:
                name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
                if name:
                    info["uploader"] = name
                    info["uploader_url"] = urljoin(base, match.group(1))

        tags_block = datalist("Tags")
        if tags_block:
            tags = []
            for match in re.finditer(
                    r'<a\b[^>]*href="/tag/[^"]+"[^>]*>(.*?)</a>',
                    tags_block.group(1), re.S | re.I):
                name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(1)))
                if name:
                    tags.append(name)
            if tags:
                info["tags"] = list(dict.fromkeys(tags))

        if not info.get("upload_date"):
            date = self._html_search_meta(
                ("ya:ovs:upload_date",), webpage, default=None)
            if date:
                info["upload_date"] = _upload_date(date)
        return info


class TrahKinoIE(_KvsTubeIE):
    _SITE = "trahkino.cc"
    _VALID_URL = (
        r"https?://(?:www\.)?trahkino\.(?:cc|net)/video/"
        r"(?:[A-Za-z0-9]+/)?(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": "https://trahkino.cc/video/469406/",
            "info_dict": {
                "id": "469406",
                "title": (
                    "The table held up, but she didn't\u2014she came a minute "
                    "later"
                ),
                "ext": "mp4",
                "duration": 2159,
                "upload_date": "20260702",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]



class XxxiIE(_KvsTubeIE):
    _SITE = "xxxi.porn"
    _VALID_URL = (
        r"https?://(?:[a-z0-9-]+\.)*xxxi\.porn/"
        r"(?:video|embed)/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": "https://xxxi.porn/video/216141",
            "info_dict": {
                "id": "216141",
                "title": "The End of Anal Events",
                "ext": "mp4",
                "duration": 1941,
                "upload_date": "20261120",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]



class InxxxIE(_KvsTubeIE):
    _SITE = "inxxx.com"
    _VALID_URL = (
        r"https?://(?:www\.)?inxxx\.com/"
        r"(?:v/(?P<id>[^/?#]+)|embed/\d+)"
    )
    _DURATION_RE = r'"duration"\s*:\s*"(?P<duration>PT[^"]+)"'
    _TESTS = [
        {
            "url": (
                "https://www.inxxx.com/v/"
                "brutal-handjob-by-horny-brunette-angelica-heart.xxx-video"
            ),
            "info_dict": {
                "id": "135240",
                "title": (
                    "Brutal Handjob By Horny Brunette - Angelica Heart"
                ),
                "ext": "mp4",
                "duration": 355,
                "upload_date": "20240116",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.inxxx.com/embed/135240",
            "only_matching": True,
        },
    ]

    @classmethod
    def _match_id(cls, url):
        match = re.search(r"/embed/(\d+)", url)
        if match:
            return match.group(1)
        return super()._match_id(url)


class AnaldinIE(_KvsTubeIE):
    _SITE = "analdin.xxx"
    _VALID_URL = (
        r"https?://(?:www\.)?analdin\.xxx/videos/(?P<id>\d+)"
    )
    # The duration is not in flashvars or an OG tag on this template.
    _DURATION_RE = r'<li class="hp-duration">\s*(?P<duration>[^<]+)'
    _TESTS = [
        {
            "url": (
                "https://www.analdin.xxx/videos/121106/"
                "super-skinny-and-tiny-18yo-brunette-fucked-on-massage-table/"
            ),
            "info_dict": {
                "id": "121106",
                "title": (
                    "Super skinny and tiny 18yo brunette fucked on "
                    "massage table"
                ),
                "ext": "mp4",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]


class GayXNowIE(_KvsTubeIE):
    _SITE = "gayxnow.com"
    _VALID_URL = (
        r"https?://(?:www\.)?gayxnow\.com/video/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://www.gayxnow.com/video/200950/"
                "brunette-bareback-tristan-adler-nicholas-romero/"
            ),
            "info_dict": {
                "id": "200950",
                "title": (
                    "Brunette Bareback - Tristan Adler, Nicholas Romero"
                ),
                "ext": "mp4",
                "duration": 1141,
                "upload_date": "20250424",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]


class Gay0DayIE(_KvsTubeIE):
    _SITE = "gay0day.com"
    _VALID_URL = (
        r"https?://(?:www\.)?gay0day\.com/videos/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://gay0day.com/videos/257350/"
                "inexperienced-teens-bisexual-threesome-way-mmf/"
            ),
            "info_dict": {
                "id": "257350",
                "title": (
                    "inexperienced teens bisexual threesome way mmf"
                ),
                "ext": "mp4",
                "duration": 540,
                "upload_date": "20220623",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._fetch_page(url, video_id)
        data = _ld_video_object(webpage)

        title = (
            _clean_text(data.get("name"))
            or self._og_search_title(webpage, default=None)
            or f"Video {video_id}"
        )

        formats = []
        seen = set()
        for match in re.finditer(r"<source\b[^>]*>", webpage, re.I):
            tag = match.group(0)
            src = re.search(r'\bsrc\s*=\s*["\']([^"\']+)["\']', tag, re.I)
            if not src:
                continue
            format_url = _absolute_url(url, src.group(1))
            if not format_url or format_url in seen:
                continue
            seen.add(format_url)
            label_match = re.search(
                r'\btitle\s*=\s*["\']([^"\']+)["\']', tag, re.I)
            label = _clean_text(label_match.group(1)) if label_match else None
            resolution = parse_resolution(label or format_url)
            format_id = label
            if not format_id and resolution.get("height"):
                format_id = f"{resolution['height']}p"
            fmt = {
                "url": format_url,
                "ext": determine_ext(format_url) or "mp4",
                "format_id": format_id,
                "http_headers": {"Referer": url},
            }
            if resolution:
                fmt.update(resolution)
            formats.append(fmt)

        if not formats:
            content = _clean_text(data.get("contentUrl"))
            if content:
                format_url = _absolute_url(url, content)
                formats = [{
                    "url": format_url,
                    "ext": determine_ext(format_url) or "mp4",
                    "format_id": "source",
                    "http_headers": {"Referer": url},
                }]
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page",
                expected=True,
            )

        webpage_url = _canonical_url(webpage, url)
        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": webpage_url,
        }

        thumbnail = (
            _clean_text(data.get("thumbnailUrl"))
            or self._og_search_thumbnail(webpage, default=None)
        )
        if isinstance(data.get("thumbnailUrl"), list):
            thumbnail = _clean_text(
                next(iter(data["thumbnailUrl"]), None))
        if thumbnail:
            info["thumbnail"] = _absolute_url(url, thumbnail)

        duration = _parse_duration(data.get("duration"))
        if duration:
            info["duration"] = duration

        upload_date = _upload_date(data.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date

        description = _clean_text(data.get("description"))
        if description and re.match(
                r"(?i)^watch\s.+?\s+gay porn video hd as completely free\.",
                description):
            description = None
        if description:
            info["description"] = description

        categories = _labelled_links(
            webpage, "Categories", "/categories/", webpage_url)
        tags = _labelled_links(
            webpage, "Tags", "/tags/", webpage_url)
        if categories:
            info["categories"] = categories
        if tags:
            info["tags"] = tags

        return info


class PornBimboIE(_KvsTubeIE):
    _SITE = "pornbimbo.com"
    _VALID_URL = (
        r"https?://(?:www\.)?pornbimbo\.com/(?:video|embed)/(?P<id>\d+)"
    )
    # Duration is only in the tab's "Duration: <em>37:20</em>" row.
    _DURATION_RE = r"Duration:\s*<em[^>]*>(?P<duration>[^<]+)</em>"
    _TESTS = [
        {
            "url": (
                "https://pornbimbo.com/video/6112/"
                "cumeatingcuckolds-edyn-blair-hardcore"
            ),
            "info_dict": {
                "id": "6112",
                "title": "CumEatingCuckolds - Edyn Blair Hardcore",
                "ext": "mp4",
                "duration": 2240,
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]


class PornoReinoIE(_KvsTubeIE):
    _SITE = "pornoreino.com"
    _VALID_URL = (
        r"https?://(?:(?:en|www|pt)\.)?pornoreino\.com/"
        r"(?:videos/|embed/)(?P<id>[^/?#]+)"
    )
    _TESTS = [
        {
            "url": (
                "https://en.pornoreino.com/videos/"
                "alina-li-monta-una-dura-polla-blanca"
            ),
            "info_dict": {
                "id": "13550",
                "title": "Alina Li rides a hard white cock",
                "ext": "mp4",
                "duration": 318,
                "upload_date": "20170424",
                "age_limit": 18,
                "cast": ["Alina Li", "Erik Everhard"],
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://en.pornoreino.com/embed/25154",
            "only_matching": True,
        },
    ]

    def _extract_flashvars_info(self, url, url_id, webpage, flashvars):
        info = super()._extract_flashvars_info(
            url, url_id, webpage, flashvars)
        video = _ld_video_object(webpage)
        actors = video.get("actor") or []
        if isinstance(actors, dict):
            actors = [actors]
        cast = []
        for actor in actors:
            if not isinstance(actor, dict):
                continue
            name = _clean_text(actor.get("name"))
            if name:
                cast.append(name)
        if cast and not info.get("cast"):
            info["cast"] = cast
        description = re.search(
            r'<div class="description">\s*(.*?)\s*</div>',
            webpage,
            re.S | re.I,
        )
        if description:
            text = _clean_text(re.sub(
                r"<[^>]+>", " ", description.group(1)))
            if text:
                info["description"] = text
        return info


class XGroovyIE(_KvsTubeIE):
    _SITE = "xgroovy.com"
    _VALID_URL = (
        r"https?://(?:www\.)?xgroovy\.com/videos/(?P<id>\d+)"
    )
    _TESTS = [
        {
            "url": (
                "https://xgroovy.com/videos/775767/"
                "curly-ginger-got-pounded-rough-before-him-cumming-into-"
                "her-mouth/"
            ),
            "info_dict": {
                "id": "775767",
                "title": (
                    "Curly ginger got pounded rough, before him cumming "
                    "into her mouth"
                ),
                "ext": "mp4",
                "duration": 677,
                "upload_date": "20260831",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._download_webpage(url, video_id)

        data = {}
        for match in re.finditer(
                r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
                r"(.*?)</script>", webpage, re.S | re.I):
            try:
                candidate = json.loads(match.group(1).strip())
            except (TypeError, ValueError):
                continue
            if (isinstance(candidate, dict)
                    and str(candidate.get("@type", "")).casefold()
                    == "videoobject"):
                data = candidate
                break

        title = (
            _clean_text(data.get("name"))
            or self._og_search_title(webpage, default=None)
            or f"Video {video_id}"
        )

        formats = []
        seen = set()
        for match in re.finditer(r"<source\b[^>]*>", webpage, re.I):
            tag = match.group(0)
            src = re.search(r'\bsrc\s*=\s*["\']([^"\']+)["\']', tag, re.I)
            if not src:
                continue
            format_url = _absolute_url(url, src.group(1))
            if not format_url or format_url in seen:
                continue
            seen.add(format_url)
            label_match = re.search(
                r'\btitle\s*=\s*["\']([^"\']+)["\']', tag, re.I)
            label = _clean_text(label_match.group(1)) if label_match else None
            fmt = {
                "url": format_url,
                "ext": determine_ext(format_url) or "mp4",
                "format_id": label or None,
                "http_headers": {"Referer": url},
            }
            resolution = parse_resolution(label or format_url)
            if resolution:
                fmt.update(resolution)
            formats.append(fmt)

        if not formats:
            content = _clean_text(data.get("contentUrl"))
            if content:
                format_url = _absolute_url(url, content)
                formats = [{
                    "url": format_url,
                    "ext": determine_ext(format_url) or "mp4",
                    "format_id": "source",
                    "http_headers": {"Referer": url},
                }]
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page",
                expected=True,
            )

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": _canonical_url(webpage, url),
        }

        thumbnail = (
            _clean_text(data.get("thumbnailUrl"))
            or self._og_search_thumbnail(webpage, default=None)
        )
        if isinstance(data.get("thumbnailUrl"), list):
            thumbnail = _clean_text(
                next(iter(data["thumbnailUrl"]), None))
        if thumbnail:
            info["thumbnail"] = _absolute_url(url, thumbnail)

        duration = _parse_duration(data.get("duration"))
        if duration:
            info["duration"] = duration

        upload_date = _upload_date(data.get("uploadDate"))
        if upload_date:
            info["upload_date"] = upload_date

        description = _clean_text(data.get("description"))
        if description:
            info["description"] = description

        tags_block = re.search(
            r'<div class="meta-data[^"]*"[^>]*>(.*?)</div>',
            webpage, re.S | re.I)
        if tags_block:
            tags = [
                _clean_text(re.sub(r"<[^>]+>", "", inner))
                for inner in re.findall(
                    r'<a\b[^>]*href="[^"]*/tags/[^"]*"[^>]*>(.*?)</a>',
                    tags_block.group(1), re.S | re.I)
            ]
            tags = [tag for tag in tags if tag]
            if tags:
                info["tags"] = tags

        return info


# ---------------------------------------------------------------------------
# Cloudflare-gated members
# ---------------------------------------------------------------------------


def _labelled_block(webpage, label):
    start = webpage.find(label + ":")
    if start < 0:
        return ""
    segment = webpage[start + len(label) + 1:start + 30000]
    return segment.split("</div>")[0]


def _labelled_links(webpage, label, href_part, base):
    names = []
    for match in re.finditer(
            r"<a\b[^>]*href=\"([^\"]*%s[^\"]*)\"[^>]*>(.*?)</a>"
            % re.escape(href_part), _labelled_block(webpage, label),
            re.S | re.I):
        name = _clean_text(match.group(2))
        if name:
            names.append(name)
    return names


def _cookie_egress_key(proxy):
    text = str(proxy or "").strip()
    if not text:
        return "direct"
    parts = urllib.parse.urlsplit(text)
    if not parts.hostname:
        return text
    user = parts.username or ""
    auth = user + "@" if user else ""
    port = ":{}".format(parts.port) if parts.port else ""
    return "{}://{}{}{}".format(
        (parts.scheme or "http").casefold(), auth, parts.hostname, port)


def _cookie_store_file():
    configured = os.environ.get("XSCRAPE_COOKIE_DIR")
    if configured and configured.strip():
        path = (
            Path(configured.strip()).expanduser() / "cookies.json")
        return path if path.is_file() else None
    candidates = []
    here = Path(__file__).resolve()
    for parents in (3, 2):
        try:
            candidates.append(
                here.parents[parents] / "_xscrape_shared" / ".state"
                / "cookies" / "cookies.json")
        except IndexError:
            pass
    candidates.append(
        Path.home() / ".cache" / "xscrape" / "cookies" / "cookies.json")
    for path in candidates:
        if path.is_file():
            return path
    return None


def _bound_clearance_headers(url, proxy):
    """Replay solver clearance cookies stored by the Stash scraper."""
    path = _cookie_store_file()
    if path is None:
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    cookies = payload.get("cookies") if isinstance(payload, dict) else None
    if not isinstance(cookies, list):
        return {}
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").casefold()
    request_path = parts.path or "/"
    scheme = parts.scheme or ""
    egress = _cookie_egress_key(proxy)
    now = time.time()
    selected = []
    bound_ua = None
    for entry in cookies:
        if not isinstance(entry, dict):
            continue
        binding = entry.get("binding")
        if not isinstance(binding, dict):
            continue
        if str(binding.get("egress") or "") != egress:
            continue
        try:
            if entry.get("expires") is not None and float(
                    entry["expires"]) <= now:
                continue
        except (TypeError, ValueError):
            pass
        if entry.get("secure") and scheme != "https":
            continue
        cookie_path = str(entry.get("path") or "/")
        if not (request_path == cookie_path
                or (request_path.startswith(cookie_path)
                    and (cookie_path.endswith("/")
                         or request_path[len(cookie_path)] == "/"))):
            continue
        domain = str(entry.get("domain") or "").casefold().lstrip(".")
        if not (host == domain or host.endswith("." + domain)):
            continue
        selected.append(entry)
        bound_ua = str(binding.get("user_agent") or bound_ua or "")
    if not selected:
        return {}
    selected.sort(
        key=lambda item: (
            len(str(item.get("path") or "/")), str(item.get("name"))),
        reverse=True)
    headers = {
        "Cookie": "; ".join(
            "{}={}".format(item["name"], item["value"])
            for item in selected),
    }
    if bound_ua:
        headers["User-Agent"] = bound_ua
    return headers


class FourKPornIE(_KvsTubeIE):
    _SITE = "4kporn.xxx"
    _VALID_URL = (
        r"https?://(?:www\.)?4kporn\.xxx/(?:videos|embed)/(?P<id>\d+)"
    )
    _GENERIC_DESCRIPTIONS = frozenset({
        "find the best and latest hd porn videos here, "
        "search by tag, category, model, date.",
    })
    _SOLVER_TIMEOUT_MS = int(
        os.environ.get("KVS_FLARESOLVERR_TIMEOUT_MS") or 60000)
    _TESTS = [
        {
            "url": (
                "https://4kporn.xxx/videos/22144/"
                "college-slut-s-first-time9/"
            ),
            "info_dict": {
                "id": "22144",
                "title": (
                    "College Slut's First Time Swinger Party - "
                    "Facialized by Multiple Men"
                ),
                "ext": "mp4",
                "duration": 598,
                "upload_date": "20201206",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
            "skip": "Cloudflare challenge requires curl_cffi or FlareSolverr",
        },
        {
            "url": "https://4kporn.xxx/embed/22144",
            "only_matching": True,
        },
    ]

    def _fetch_page(self, url, video_id):
        try:
            from curl_cffi import requests as curl_requests
        except ImportError:
            curl_requests = None
        proxy = _solver_proxy(self)
        if curl_requests is not None:
            headers = {
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;"
                    "q=0.9,*/*;q=0.8"
                ),
                "Accept-Language": "en-US,en;q=0.9",
            }
            headers.update(_bound_clearance_headers(url, proxy))
            kwargs = {
                "impersonate": (
                    os.environ.get("KVS_IMPERSONATE", "chrome") or "chrome"),
                "timeout": 30,
                "headers": headers,
                "allow_redirects": True,
            }
            if proxy:
                kwargs["proxies"] = {"http": proxy, "https": proxy}
            try:
                response = curl_requests.get(url, **kwargs)
                if (response.status_code < 400
                        and not _looks_blocked(response.text)):
                    return response.text
            except Exception:
                pass
        solved = _solver_page(
            url, proxy, timeout_ms=self._SOLVER_TIMEOUT_MS)
        if solved is not None and not _looks_blocked(solved):
            return solved
        raise ExtractorError(
            "Cloudflare challenge. Install curl_cffi or configure "
            "FlareSolverr/Byparr.",
            expected=True,
        )


class Love4PornIE(_KvsTubeIE):
    _SITE = "love4porn.com"
    _VALID_URL = (
        r"https?://(?:www\.)?love4porn\.com/(?:videos|embed)/(?P<id>\d+)"
    )
    _SOLVER = True
    _TESTS = [
        {
            "url": "https://love4porn.com/videos/1056100/x/",
            "info_dict": {
                "id": "1056100",
                "ext": "mp4",
                "duration": 430,
                "upload_date": "20250526",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
            "skip": "Cloudflare challenge requires a configured FlareSolverr",
        },
    ]


class CrazyPornIE(_KvsTubeIE):
    _SITE = "crazyporn.xxx"
    _VALID_URL = (
        r"https?://(?:www\.)?crazyporn\.xxx/(?:videos|embed)/(?P<id>\d+)"
    )
    _SOLVER = True
    _TESTS = [
        {
            "url": "https://crazyporn.xxx/videos/59108/x/",
            "info_dict": {
                "id": "59108",
                "ext": "mp4",
                "duration": 786,
                "upload_date": "20210102",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
            "skip": "Cloudflare challenge requires a configured FlareSolverr",
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        webpage = self._fetch_page(url, video_id)

        flashvars = _find_flashvars(webpage)
        if flashvars is None:
            # The scene plays through an embedded Love4Porn (KVS) player.
            embed = self._og_search_property("video", webpage, default=None)
            if not embed:
                match = re.search(
                    r'<iframe\b[^>]*\bsrc="([^"]*love4porn\.com/embed/[^"]*)"',
                    webpage, re.I)
                embed = match.group(1) if match else None
            if not embed:
                raise ExtractorError(
                    "Could not find the embedded player for the scene",
                    expected=True,
                )
            embed = _absolute_url(url, embed)
            embed_page = _solver_page(embed, _solver_proxy(self))
            if not embed_page:
                raise ExtractorError(
                    "Could not fetch the embedded player page",
                    expected=True,
                )
            flashvars = _find_flashvars(embed_page)
            if flashvars is None:
                raise ExtractorError(
                    "Could not find the player configuration",
                    expected=True,
                )
            formats = self._flashvars_formats(flashvars, url)
        else:
            formats = self._flashvars_formats(flashvars, url)
        if not formats:
            raise ExtractorError(
                "No downloadable video files found on the page",
                expected=True,
            )

        title = (
            self._og_search_title(webpage, default=None)
            or self._html_search_regex(
                r"<h1[^>]*>(.*?)</h1>", webpage, "title", default=None)
        )
        title = _clean_text(title) or f"Video {video_id}"

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
            "webpage_url": _canonical_url(webpage, url),
        }

        thumbnail = self._og_search_thumbnail(webpage, default=None)
        if thumbnail:
            info["thumbnail"] = _absolute_url(url, thumbnail)

        duration = re.search(
            r'itemprop="duration"\s+content="([^"]+)"', webpage, re.I)
        if duration and _parse_duration(duration.group(1)):
            info["duration"] = _parse_duration(duration.group(1))

        upload_date = re.search(
            r'itemprop="(?:uploadDate|datePublished|dateCreated)"'
            r'\s+content="([^"]+)"', webpage, re.I)
        if upload_date and _upload_date(upload_date.group(1)):
            info["upload_date"] = _upload_date(upload_date.group(1))

        categories = _labelled_links(
            webpage, "Categories", "/categories/", url)
        tags = _labelled_links(webpage, "Tags", "/tags/", url)
        if categories:
            info["categories"] = categories
        if tags:
            info["tags"] = tags

        cast = []
        for match in re.finditer(
                r"<a\b[^>]*href=\"[^\"]*/models/[^\"]*\"[^>]*>(.*?)</a>",
                _labelled_block(webpage, "Models"), re.S | re.I):
            name = _clean_text(match.group(1))
            if name:
                cast.append(name)
        if cast:
            info["cast"] = cast

        return info


class XCafeIE(_KvsTubeIE):
    _SITE = "xcafe.com"
    _VALID_URL = (
        r"https?://(?:www\.)?xcafe\.com/(?:embed/)?(?P<id>\d+)(?:/|$)"
    )
    _UPLOADER_RE = (
        r'<div\b[^>]*\bitemprop="productionCompany"[^>]*>.*?'
        r'<meta\b[^>]*\bitemprop="name"[^>]*\bcontent="(?P<uploader>[^"]+)"'
    )
    _TESTS = [
        {
            "url": "https://xcafe.com/23724/",
            "info_dict": {
                "id": "23724",
                "title": (
                    "Long haired slim beauty Leila exposes her tight "
                    "body in the wild"
                ),
                "ext": "mp4",
                "duration": 570,
                "upload_date": "20150524",
                "age_limit": 18,
                "uploader": "WTF Pass",
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://xcafe.com/embed/23724/",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        url_id = self._match_id(url)
        webpage = self._fetch_page(url, url_id)
        flashvars = _xcafe_flashvars(webpage, url)
        if not flashvars.get("video_url"):
            raise ExtractorError(
                "Unable to extract the video source from the xCafe page",
                expected=True,
            )
        return self._extract_flashvars_info(
            url, url_id, webpage, flashvars)


class OkXxxIE(_KvsTubeIE):
    _SITE = "ok.xxx"
    _VALID_URL = (
        r"https?://(?:[a-z0-9-]+\.)*ok\.xxx/(?:video|embed)/(?P<id>\d+)"
    )
    _UPLOADER_RE = r'"author"\s*:\s*"(?P<uploader>[^"]+)"'
    _TESTS = [
        {
            "url": "https://ok.xxx/video/618291/",
            "info_dict": {
                "id": "618291",
                "title": "Emma Brown Ass Stretched Until She Can\u2019t Walk",
                "ext": "mp4",
                "duration": 386,
                "upload_date": "20250816",
                "age_limit": 18,
                "uploader": "Ferr-Art",
                "cast": ["Emma Brown"],
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://ok.xxx/embed/618291",
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        url_id = self._match_id(url)
        page_url = url
        if "/embed/" in url:
            page_url = f"https://ok.xxx/video/{url_id}/"
        webpage = self._fetch_page(page_url, url_id)
        flashvars = _okxxx_flashvars(webpage, page_url)
        if not flashvars.get("video_url"):
            raise ExtractorError(
                "Unable to extract the video sources from the OK.XXX page",
                expected=True,
            )
        return self._extract_flashvars_info(
            page_url, url_id, webpage, flashvars)


class PornkutIE(_KvsTubeIE):
    _SITE = "pornkut.com"
    _VALID_URL = (
        r"https?://(?:[a-z0-9-]+\.)*pornkut\.com/"
        r"(?:videos|embed)/(?P<id>\d+)"
    )
    _DURATION_RE = r'"duration"\s*:\s*"(PT[^"]+)"'
    _TESTS = [
        {
            "url": (
                "https://www.pornkut.com/videos/37980/"
                "mattiedoll-deepthroats-gives-a-pov-handjob-to-her-counselor/"
            ),
            "info_dict": {
                "id": "37980",
                "title": (
                    "MattieDoll deepthroats & gives a POV handjob to "
                    "her counselor"
                ),
                "ext": "mp4",
                "duration": 126,
                "upload_date": "20190924",
                "age_limit": 18,
            },
            "params": {"skip_download": True},
        },
        {
            "url": "https://www.pornkut.com/embed/37980/",
            "only_matching": True,
        },
    ]


class TeenPorn24IE(_KvsTubeIE):
    _SITE = "teenporn24.net"
    _VALID_URL = (
        r"https?://(?:[a-z0-9-]+\.)*teenporn24\.net/"
        r"(?:videos|embed)/(?P<id>\d+)"
    )
    _DURATION_RE = (
        r'icon-time[^>]*>\s*</i>\s*<em[^>]*>(?P<duration>[^<]+)</em>'
    )
    _TESTS = [
        {
            "url": (
                "https://teenporn24.net/videos/4942/"
                "lucky-guy-gets-to-bang-these-two-petite-sexy-babes-"
                "sandra-luberc-and-angie-koks/"
            ),
            "info_dict": {
                "id": "4942",
                "title": (
                    "Lucky guy gets to bang these two petite sexy babes "
                    "Sandra Luberc and Angie Koks"
                ),
                "ext": "mp4",
                "duration": 1421,
                "age_limit": 18,
                "cast": ["Sandra Luberc", "Angie Koks"],
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://mac.teenporn24.net/videos/4942/"
                "lucky-guy-gets-to-bang-these-two-petite-sexy-babes-"
                "sandra-luberc-and-angie-koks/"
            ),
            "only_matching": True,
        },
    ]

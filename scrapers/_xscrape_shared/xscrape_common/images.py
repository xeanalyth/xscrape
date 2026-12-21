# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fetch images through a scraper's own session and return data: URIs.

Stash downloads every image URL returned by a scraper using its own HTTP
context.  For sites that need the scraper's cookies, browser fingerprint,
Referer or proxy, that second request fails or is cancelled when the scrape
context ends.  Embedding the bytes as a ``data:`` URI in the scrape result
avoids the extra request entirely.

Call :func:`get_image_data_url` only for final object lookups (for example
``sceneByURL``, ``sceneByQueryFragment`` and ``performerByURL``), never for
``sceneByName``/``performerByName`` search results.  Pass the same session or
client the scraper used for the page so cookies, proxy settings, headers and
impersonation match.
"""

from __future__ import annotations

import base64
import urllib.parse
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

DEFAULT_TIMEOUT = 20.0
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
IMAGE_ACCEPT = "image/avif,image/webp,image/*,*/*;q=0.8"

_MAGIC_MIMES = (
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


def _header_value(headers: Any, name: str) -> str:
    if headers is None:
        return ""
    try:
        value = headers.get(name)
    except Exception:
        value = None
    if value is not None:
        return str(value)
    try:
        items = headers.items()
    except Exception:
        return ""
    wanted = name.casefold()
    for key, item in items:
        if str(key).casefold() == wanted:
            return str(item or "")
    return ""


def _sniff_mime(body: bytes) -> Optional[str]:
    for prefix, mime in _MAGIC_MIMES:
        if body.startswith(prefix):
            return mime
    if len(body) >= 12 and body[:4] == b"RIFF" and body[8:12] == b"WEBP":
        return "image/webp"
    if len(body) >= 12 and body[4:8] == b"ftyp":
        brand = body[8:12]
        if brand in (b"avif", b"avis"):
            return "image/avif"
    if body.startswith(b"BM"):
        return "image/bmp"
    return None


def _normalise_mime(content_type: str, body: bytes) -> Optional[str]:
    header = str(content_type or "").split(";", 1)[0].strip().casefold()
    if header == "image/jpg":
        header = "image/jpeg"
    sniffed = _sniff_mime(body)
    if header.startswith("image/"):
        if header in ("image/*", "image/unknown") and sniffed:
            return sniffed
        # Some CDNs answer a generic image/* or the wrong concrete type.
        if sniffed and header in (
                "image/jpeg", "image/png", "image/gif", "image/webp",
                "image/avif", "image/bmp"):
            return sniffed
        return header
    if not header or header in (
            "application/octet-stream", "binary/octet-stream"):
        return sniffed
    return None


def _absolute_url(url: Any, base_url: Optional[str]) -> Optional[str]:
    text = str(url or "").strip()
    if not text:
        return None
    if text.startswith("//"):
        text = "https:" + text
    parts = urllib.parse.urlsplit(text)
    if not parts.scheme:
        if not base_url:
            return None
        text = urllib.parse.urljoin(str(base_url), text)
        parts = urllib.parse.urlsplit(text)
    if parts.scheme.casefold() not in ("http", "https") or not parts.netloc:
        return None
    return text


def _merge_headers(headers: Optional[Mapping[str, str]],
                   referer: Optional[str]) -> Dict[str, str]:
    merged = {str(key): str(value)
              for key, value in (headers or {}).items()}
    if not any(key.casefold() == "accept" for key in merged):
        merged["Accept"] = IMAGE_ACCEPT
    if referer and not any(key.casefold() == "referer" for key in merged):
        merged["Referer"] = str(referer)
    return merged


def _status_code(response: Any) -> int:
    for name in ("status_code", "status"):
        value = getattr(response, name, None)
        if value is not None:
            try:
                return int(value)
            except (TypeError, ValueError):
                continue
    return 200


def _response_headers(response: Any) -> Any:
    return getattr(response, "headers", None)


def _read_limited(response: Any, max_bytes: int) -> Optional[bytes]:
    headers = _response_headers(response)
    length = _header_value(headers, "content-length").strip()
    if length.isdigit() and int(length) > max_bytes:
        return None

    iter_content = getattr(response, "iter_content", None)
    if callable(iter_content):
        chunks = []
        total = 0
        try:
            for chunk in iter_content(chunk_size=65536):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    return None
                chunks.append(bytes(chunk))
        except TypeError:
            # A minimal test double may expose iter_content() without args.
            try:
                data = iter_content()
            except Exception:
                return None
            body = bytes(data or b"")
            return body if 0 < len(body) <= max_bytes else None
        body = b"".join(chunks)
    else:
        content = getattr(response, "content", None)
        if content is not None:
            try:
                body = bytes(content)
            except Exception:
                return None
        else:
            reader = getattr(response, "read", None)
            if callable(reader):
                try:
                    body = bytes(reader(max_bytes + 1) or b"")
                except TypeError:
                    body = bytes(reader() or b"")
                except Exception:
                    return None
            else:
                raw = getattr(response, "raw", None)
                raw_read = getattr(raw, "read", None)
                if not callable(raw_read):
                    return None
                try:
                    body = bytes(raw_read(max_bytes + 1) or b"")
                except Exception:
                    return None
    if not body or len(body) > max_bytes:
        return None
    return body


def _close_response(response: Any) -> None:
    close = getattr(response, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _session_response(session: Any, url: str, headers: Dict[str, str],
                      timeout: float) -> Any:
    get = getattr(session, "get", None)
    if not callable(get):
        raise TypeError("session has no get() method")
    kwargs = {
        "headers": headers,
        "timeout": timeout,
        "allow_redirects": True,
    }
    try:
        return get(url, stream=True, **kwargs)
    except TypeError:
        # Minimal clients and some older wrappers do not accept stream=.
        pass
    try:
        return get(url, **kwargs)
    except TypeError:
        return get(url, headers=headers, timeout=timeout)


def _client_response(client: Callable[..., Any], url: str,
                     headers: Dict[str, str], timeout: float) -> Any:
    try:
        return client(url, headers=headers, timeout=timeout)
    except TypeError:
        return client(url)


def _payload(response: Any, max_bytes: int) -> Tuple[Optional[bytes], str]:
    if isinstance(response, tuple) and len(response) == 2:
        body, content_type = response
        if isinstance(body, str):
            body = body.encode("latin-1", "ignore")
        try:
            body = bytes(body or b"")
        except Exception:
            return None, ""
        if not body or len(body) > max_bytes:
            return None, ""
        return body, str(content_type or "")
    if isinstance(response, (bytes, bytearray)):
        body = bytes(response)
        return (body, "") if 0 < len(body) <= max_bytes else (None, "")

    status = _status_code(response)
    if status < 200 or status >= 300:
        return None, ""
    body = _read_limited(response, max_bytes)
    if body is None:
        return None, ""
    content_type = _header_value(_response_headers(response), "content-type")
    return body, content_type


def get_image_data_url(
        url: Any,
        *,
        session: Any = None,
        client: Optional[Callable[..., Any]] = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = DEFAULT_MAX_BYTES,
        headers: Optional[Mapping[str, str]] = None,
        referer: Optional[str] = None,
        base_url: Optional[str] = None,
        cache: Optional[Dict[str, Optional[str]]] = None) -> Optional[str]:
    """Fetch *url* and return ``data:image/<type>;base64,...`` or ``None``.

    ``session`` is a requests/curl_cffi-like object with ``get()``; ``client``
    is a callable ``client(url, headers=..., timeout=...)`` returning either a
    response-like object or ``(body, content_type)``.  Supplying the scraper's
    own session is preferred so cookies, headers, impersonation and proxy
    settings are reused.  Failures return ``None`` (never the original URL) so
    Stash does not retry it in a different HTTP context.  If *cache* is given,
    results (including failures) are deduplicated by resolved URL for the
    duration of the scrape run.
    """
    text = str(url or "").strip()
    if not text:
        return None
    if text.casefold().startswith("data:"):
        return text if text.casefold().startswith("data:image/") else None
    absolute = _absolute_url(text, base_url)
    if not absolute:
        return None
    if cache is not None and absolute in cache:
        return cache[absolute]
    if max_bytes <= 0:
        result = None
    elif session is None and client is None:
        result = None
    else:
        result = None
        response = None
        try:
            request_headers = _merge_headers(headers, referer)
            if session is not None:
                response = _session_response(
                    session, absolute, request_headers, timeout)
            else:
                response = _client_response(
                    client, absolute, request_headers, timeout)
            body, content_type = _payload(response, max_bytes)
            if body:
                mime = _normalise_mime(content_type, body)
                if mime:
                    encoded = base64.b64encode(body).decode("ascii")
                    result = "data:%s;base64,%s" % (mime, encoded)
        except Exception:
            result = None
        finally:
            if response is not None:
                _close_response(response)
    if cache is not None:
        cache[absolute] = result
    return result

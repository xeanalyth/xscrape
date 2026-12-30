# SPDX-License-Identifier: AGPL-3.0-or-later
"""Small HTTP and HTML helpers shared by simple studio script scrapers."""

from __future__ import annotations

import html as _html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy",
    "ALL_PROXY", "all_proxy",
)
_SPACE_RE = re.compile(r"\s+")


class WebError(RuntimeError):
    """Raised when a page cannot be fetched or returns an HTTP error."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


def normalise_proxy(value: Any) -> Optional[str]:
    text = str(value or "").strip()
    if not text:
        return None
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def proxy_for(site: Optional[str] = None) -> Optional[str]:
    names = []
    if site:
        names.append(site.upper().replace("-", "_") + "_PROXY")
    names.extend(PROXY_ENV_VARS)
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return normalise_proxy(value)
    return None


def _header_map(headers: Optional[Mapping[str, str]],
                url: str, referer: Optional[str]) -> Dict[str, str]:
    merged = {str(k): str(v) for k, v in (headers or {}).items()}
    lowered = {k.casefold() for k in merged}
    if "user-agent" not in lowered:
        merged["User-Agent"] = DEFAULT_USER_AGENT
    if "accept" not in lowered:
        merged["Accept"] = (
            "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8")
    if "accept-language" not in lowered:
        merged["Accept-Language"] = "en-US,en;q=0.9"
    if referer and "referer" not in lowered:
        merged["Referer"] = referer
    return merged


def _cookie_header(cookies: Optional[Any]) -> str:
    if not cookies:
        return ""
    if isinstance(cookies, str):
        return cookies
    if isinstance(cookies, Mapping):
        return "; ".join(f"{k}={v}" for k, v in cookies.items())
    return ""


def get_text(url: str, *, site: Optional[str] = None,
             headers: Optional[Mapping[str, str]] = None,
             cookies: Optional[Any] = None,
             impersonate: Optional[str] = None,
             timeout: float = 30.0,
             data: Optional[Any] = None,
             referer: Optional[str] = None,
             proxy: Optional[str] = None) -> str:
    """Fetch *url* through the configured proxy and return decoded text.

    ``curl_cffi`` is used when installed because several of the studio sites
    check a browser TLS fingerprint.  A plain urllib fallback keeps the helper
    usable in minimal environments and tests.
    """
    proxy_url = normalise_proxy(proxy) if proxy is not None else proxy_for(site)
    request_headers = _header_map(headers, url, referer)
    cookie = _cookie_header(cookies)
    if cookie and not any(k.casefold() == "cookie" for k in request_headers):
        request_headers["Cookie"] = cookie
    try:
        from curl_cffi import requests as curl_requests  # type: ignore
    except ImportError:
        curl_requests = None
    if curl_requests is not None:
        proxies = None
        if proxy_url:
            proxies = {"http": proxy_url, "https": proxy_url}
        session = curl_requests.Session(
            impersonate=impersonate or "chrome", proxies=proxies)
        try:
            if data is not None:
                response = session.post(
                    url, data=data, headers=request_headers,
                    timeout=timeout, allow_redirects=True)
            else:
                response = session.get(
                    url, headers=request_headers, timeout=timeout,
                    allow_redirects=True)
        except Exception as exc:
            raise WebError(f"request failed for {url}: {exc}") from exc
        status = int(getattr(response, "status_code", 0) or 0)
        if not 200 <= status < 300:
            raise WebError(f"HTTP {status} for {url}", status=status)
        return str(getattr(response, "text", "") or "")
    handlers: List[Any] = []
    if proxy_url:
        handlers.append(urllib.request.ProxyHandler(
            {"http": proxy_url, "https": proxy_url}))
    opener = urllib.request.build_opener(*handlers)
    body = data.encode("utf-8") if isinstance(data, str) else data
    request = urllib.request.Request(
        url, data=body, headers=request_headers,
        method="POST" if data is not None else "GET")
    try:
        with opener.open(request, timeout=timeout) as response:
            raw = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
            return raw.decode(charset, "replace")
    except urllib.error.HTTPError as exc:
        raise WebError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise WebError(f"request failed for {url}: {exc}") from exc


def looks_like_age_gate(text: str) -> bool:
    """Return True for the AdultEmpire-style self-confirmation age gate."""
    lowered = str(text or "").casefold()
    return ("ageconfirmationbutton" in lowered
            or "confirm you are over 18" in lowered)


def get_text_with_age_confirmation(
        url: str, *, site: Optional[str] = None,
        headers: Optional[Mapping[str, str]] = None,
        timeout: float = 30.0,
        confirmation_path: str = "/Account/AgeConfirmation",
        payload: Optional[Any] = None) -> str:
    """Fetch *url*, confirming the self-certification age gate when present.

    Some storefront sites answer the first request with an age-confirmation
    page and rely on a follow-up AJAX POST to set their session cookie.  The
    ordinary helper is stateless, so use one ``curl_cffi`` session for the
    confirmation POST and the target request when a gate is detected.
    """
    text = get_text(url, site=site, headers=headers, timeout=timeout)
    if not looks_like_age_gate(text):
        return text
    try:
        from curl_cffi import requests as curl_requests  # type: ignore
    except ImportError:
        return text
    parts = urllib.parse.urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return text
    proxy_url = proxy_for(site)
    proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    session = curl_requests.Session(
        impersonate="chrome", proxies=proxies)
    request_headers = _header_map(headers, url, None)
    request_headers.pop("Cookie", None)
    confirm_headers = {
        "User-Agent": request_headers.get("User-Agent", DEFAULT_USER_AGENT),
        "X-Requested-With": "XMLHttpRequest",
    }
    try:
        session.post(
            f"{parts.scheme}://{parts.netloc}{confirmation_path}",
            data=payload or {"ageConfirmationClicked": "true"},
            headers=confirm_headers, timeout=timeout, allow_redirects=True)
        response = session.get(
            url, headers=request_headers, timeout=timeout,
            allow_redirects=True)
        status = int(getattr(response, "status_code", 0) or 0)
        if 200 <= status < 300:
            return str(getattr(response, "text", "") or "")
    except Exception:
        return text
    return text


def get_json(url: str, **kwargs: Any) -> Any:
    text = get_text(url, **kwargs)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise WebError(f"invalid JSON from {url}: {exc}") from exc


def parse_html(markup: str) -> Any:
    from lxml import html as lxml_html
    if not str(markup or "").strip():
        return None
    try:
        return lxml_html.fromstring(markup)
    except Exception:
        return None


def clean_text(value: Any) -> str:
    text = _html.unescape(str(value or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    return _SPACE_RE.sub(" ", text).strip()


def first_text(tree: Any, xpaths: Sequence[str],
               default: str = "") -> str:
    if tree is None:
        return default
    for xpath in xpaths:
        try:
            nodes = tree.xpath(xpath)
        except Exception:
            nodes = []
        parts = []
        for node in nodes:
            if isinstance(node, str):
                parts.append(node)
            else:
                text = getattr(node, "text_content", None)
                parts.append(text() if callable(text) else str(node))
        joined = clean_text(" ".join(parts))
        if joined:
            return joined
    return default


def all_texts(tree: Any, xpaths: Sequence[str]) -> List[str]:
    if tree is None:
        return []
    values: List[str] = []
    for xpath in xpaths:
        try:
            nodes = tree.xpath(xpath)
        except Exception:
            nodes = []
        for node in nodes:
            if isinstance(node, str):
                text = node
            else:
                getter = getattr(node, "text_content", None)
                text = getter() if callable(getter) else str(node)
            text = clean_text(text)
            if text:
                values.append(text)
    return values


def first_attr(tree: Any, xpaths: Sequence[str],
               default: str = "") -> str:
    if tree is None:
        return default
    for xpath in xpaths:
        try:
            nodes = tree.xpath(xpath)
        except Exception:
            nodes = []
        for node in nodes:
            value = str(node).strip() if node is not None else ""
            if value:
                return value
    return default


def absolute_url(base: str, value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("//"):
        text = "https:" + text
    return urllib.parse.urljoin(base, text)


def unique_named(items: Iterable[Mapping[str, Any]],
                 key: str = "name") -> List[Dict[str, Any]]:
    seen = set()
    result: List[Dict[str, Any]] = []
    for item in items:
        value = str(item.get(key) or "").strip()
        folded = value.casefold()
        if not value or folded in seen:
            continue
        seen.add(folded)
        result.append(dict(item))
    return result

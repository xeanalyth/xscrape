# SPDX-License-Identifier: AGPL-3.0-or-later
"""Network and logging helpers for the xscrape Aylo family.

The helpers honour the standard proxy variables, add per-site overrides such
as ``BRAZZERS_PROXY`` and ``AYLO_PROXY``, and fall back to browser
impersonation for a blocked page when ``curl_cffi`` is installed.  Logging goes
to stderr so Stash records it with the rest of the scraper output.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, Optional

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_TIMEOUT = 15.0
PROXY_ENV_VARS = (
    "AYLO_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
NO_PROXY_ENV_VARS = ("NO_PROXY", "no_proxy")
BLOCKED_STATUS_CODES = (403, 429, 503)

try:  # requests is installed by the xscrape runtime.
    import requests
except ImportError:  # pragma: no cover - reported when a request is made
    requests = None  # type: ignore[assignment]

try:  # Optional TLS-impersonation fallback.
    from curl_cffi import requests as curl_requests
except ImportError:  # pragma: no cover - depends on the runtime environment
    curl_requests = None  # type: ignore[assignment]


## Logging


def _emit(level: str, message: str) -> None:
    print("{}: {}".format(level, message), file=sys.stderr)


def debug(message: str) -> None:
    _emit("DEBUG", message)


def info(message: str) -> None:
    _emit("INFO", message)


def warning(message: str) -> None:
    _emit("WARNING", message)


def error(message: str) -> None:
    _emit("ERROR", message)


## Settings


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().casefold() in ("1", "true", "yes", "on")


def _env_float(name: str, default: float) -> float:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    try:
        return float(value)
    except ValueError:
        return default


def user_agent() -> str:
    return os.environ.get("AYLO_USER_AGENT", "").strip() or DEFAULT_USER_AGENT


def timeout() -> float:
    return max(1.0, _env_float("AYLO_TIMEOUT", DEFAULT_TIMEOUT))


def scrape_markers() -> bool:
    return _env_bool("AYLO_SCRAPE_MARKERS", False)


def limit_image_size() -> bool:
    return _env_bool("AYLO_LIMIT_IMAGE_SIZE", True)


def debug_enabled() -> bool:
    return _env_bool("AYLO_DEBUG", False)


def minimum_similarity() -> float:
    value = _env_float("AYLO_MINIMUM_SIMILARITY", 0.75)
    return min(1.0, max(0.0, value))


def stash_graphql_url() -> str:
    return (os.environ.get("STASH_GRAPHQL_URL")
            or os.environ.get("XSCRAPE_STASH_GRAPHQL_URL")
            or "http://127.0.0.1:9999/graphql")


def _site_env_key(site_key: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", str(site_key or "").upper()).strip("_")


def _first_env(names: Iterable[str]) -> Optional[str]:
    for name in names:
        value = os.environ.get(name)
        if value and value.strip():
            return value.strip()
    return None


def _is_local_url(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname or ""
    if host in ("localhost", "127.0.0.1", "::1", "flaresolverr", "byparr", "jellyfin"):
        return True
    if host.startswith("10.10."):
        return True
    return "." not in host


def proxy_for(site_key: Optional[str] = None) -> Optional[Dict[str, str]]:
    """Return a requests-style proxy mapping for *site_key*.

    A site override such as ``BRAZZERS_PROXY`` wins over ``AYLO_PROXY``, which
    wins over the standard proxy variables.  An empty value means "no proxy".
    """
    names = []
    if site_key:
        names.append(_site_env_key(site_key) + "_PROXY")
    names.extend(PROXY_ENV_VARS)
    proxy = _first_env(names)
    if not proxy:
        return None
    return {"http": proxy, "https": proxy}


def _should_bypass(url: str) -> bool:
    if _is_local_url(url):
        return True
    if requests is None:
        return False
    try:
        return bool(requests.utils.should_bypass_proxies(
            url, _first_env(NO_PROXY_ENV_VARS)))
    except Exception:
        return False


def _proxies(url: str, site_key: Optional[str]) -> Optional[Dict[str, str]]:
    if _should_bypass(url):
        return None
    return proxy_for(site_key)


def _require_requests() -> None:
    if requests is None:
        raise RuntimeError(
            "the Aylo family needs the 'requests' package; install it with "
            "'python3 -m pip install requests'")


def _impersonated(method: str, url: str, **kwargs: Any) -> Any:
    if curl_requests is None:
        return None
    try:
        return curl_requests.request(method, url, impersonate="chrome", **kwargs)
    except Exception as exc:  # curl_cffi raises its own exception types
        debug("impersonated request to {} failed: {}".format(url, exc))
        return None


def request(
    method: str,
    url: str,
    *,
    headers: Optional[Dict[str, str]] = None,
    timeout_seconds: Optional[float] = None,
    allow_redirects: bool = True,
    site_key: Optional[str] = None,
    impersonate_on_block: bool = False,
) -> Any:
    """Perform an HTTP request with the family's proxy and UA defaults."""
    _require_requests()
    request_timeout = timeout_seconds or timeout()
    request_headers = {"User-Agent": user_agent()}
    if headers:
        request_headers.update(headers)
    kwargs = {
        "headers": request_headers,
        "timeout": request_timeout,
        "allow_redirects": allow_redirects,
        "proxies": _proxies(url, site_key),
    }
    try:
        response = requests.request(method, url, **kwargs)
    except Exception as exc:
        if impersonate_on_block:
            retry = _impersonated(
                method, url,
                headers=request_headers, timeout=request_timeout,
                allow_redirects=allow_redirects,
            )
            if retry is not None:
                return retry
        raise exc

    if impersonate_on_block and response.status_code in BLOCKED_STATUS_CODES:
        debug("{} returned {}; retrying with browser impersonation".format(
            url, response.status_code))
        retry = _impersonated(
            method, url,
            headers=request_headers, timeout=request_timeout,
            allow_redirects=allow_redirects,
        )
        if retry is not None:
            return retry
    return response


def head(
    url: str,
    *,
    allow_redirects: bool = False,
    site_key: Optional[str] = None,
    timeout_seconds: Optional[float] = None,
) -> Any:
    """Return a HEAD response, or ``None`` when the request fails."""
    try:
        return request(
            "HEAD", url,
            allow_redirects=allow_redirects,
            site_key=site_key,
            timeout_seconds=timeout_seconds,
        )
    except Exception:
        return None


def get_json(url: str, headers: Optional[Dict[str, str]] = None,
             site_key: Optional[str] = None) -> Any:
    """Fetch and decode a JSON document, returning ``None`` on failure."""
    try:
        response = request(
            "GET", url, headers=headers, site_key=site_key,
            impersonate_on_block=True,
        )
    except Exception as exc:
        error("request to {} failed: {}".format(url, exc))
        return None
    try:
        return response.json()
    except ValueError as exc:
        error("{} did not return JSON: {}".format(url, exc))
        return None


## Stash GraphQL (scene markers)


def graphql(query: str, variables: Optional[Dict[str, Any]] = None) -> Any:
    """Call Stash's GraphQL endpoint and return its ``data`` payload."""
    endpoint = stash_graphql_url()
    payload = json.dumps({
        "query": query,
        "variables": variables or {},
    }).encode("utf-8")
    request_object = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    if _should_bypass(endpoint):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    else:
        opener = urllib.request.build_opener()
    try:
        with opener.open(request_object, timeout=timeout()) as response:
            body = json.loads(response.read().decode("utf-8"))
    except Exception as exc:
        error("Stash GraphQL request failed: {}".format(exc))
        return None
    if not isinstance(body, dict) or body.get("errors"):
        error("Stash GraphQL error: {}".format(
            (body or {}).get("errors") if isinstance(body, dict) else body))
        return None
    return body.get("data")

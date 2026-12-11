# SPDX-License-Identifier: AGPL-3.0-or-later
"""FlareSolverr request helpers shared by script scrapers.

FlareSolverr does not read ``HTTP_PROXY``/``HTTPS_PROXY`` itself: an
undetected-chromedriver instance ignores the environment.  The proxy has to be
forwarded in each API payload as a ``proxy`` object.  These helpers translate a
proxy URL from the scraper environment into that object and never route the
local FlareSolverr API call through the proxy.
"""

from __future__ import annotations

import urllib.parse
from typing import Any, Dict, Mapping, Optional

# FlareSolverr accepts http, https, socks4 and socks5.  Map curl's
# remote-DNS variants onto the closest scheme.
_SCHEME_ALIASES = {
    "socks5h": "socks5",
    "socks4a": "socks4",
}


def solver_proxy_config(proxy: Optional[str]) -> Optional[Dict[str, str]]:
    """Return the FlareSolverr ``proxy`` payload block for *proxy*.

    Returns ``None`` when *proxy* is empty or unparsable, so callers can add
    the key only when a proxy is configured.
    """
    text = str(proxy or "").strip()
    if not text:
        return None
    parts = urllib.parse.urlsplit(text)
    if not parts.hostname:
        return None
    scheme = (parts.scheme or "http").casefold()
    scheme = _SCHEME_ALIASES.get(scheme, scheme)
    host = parts.hostname
    if parts.port:
        host = "%s:%d" % (host, parts.port)
    config: Dict[str, str] = {"url": "%s://%s" % (scheme, host)}
    if parts.username:
        config["username"] = urllib.parse.unquote(parts.username)
        config["password"] = urllib.parse.unquote(parts.password or "")
    return config


def apply_solver_proxy(payload: Dict[str, Any],
                       proxy: Optional[str]) -> Dict[str, Any]:
    """Add the FlareSolverr ``proxy`` block to *payload* in place."""
    config: Mapping[str, str] = solver_proxy_config(proxy) or {}
    if config:
        payload["proxy"] = dict(config)
    return payload


def persist_solution(url: str, data: Any,
                     proxy: Optional[str] = None) -> int:
    """Store cookies from a successful solver response for later replay.

    Returns the number of cookies written; a failed solve or a solution with
    no User-Agent stores nothing.
    """
    if not isinstance(data, dict):
        return 0
    if str(data.get("status") or "").casefold() != "ok":
        return 0
    solution = data.get("solution")
    if not isinstance(solution, dict):
        return 0
    from .cookies import default_store

    return default_store().solver_solution(url, solution, proxy)


def clearance_headers(url: str, proxy: Optional[str] = None
                      ) -> Dict[str, str]:
    """Return ``Cookie``/``User-Agent`` for a stored solver clearance."""
    from .cookies import default_store, egress_key

    header, user_agent = default_store().bound_header(
        url, egress=egress_key(proxy))
    headers: Dict[str, str] = {}
    if header:
        headers["Cookie"] = header
    if user_agent:
        headers["User-Agent"] = user_agent
    return headers

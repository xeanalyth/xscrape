# SPDX-License-Identifier: AGPL-3.0-or-later
"""FlareSolverr request helpers shared by script scrapers.

FlareSolverr does not read ``HTTP_PROXY``/``HTTPS_PROXY`` itself: an
undetected-chromedriver instance ignores the environment.  The proxy has to be
forwarded in each API payload as a ``proxy`` object.  These helpers translate a
proxy URL from the scraper environment into that object and never route the
local FlareSolverr API call through the proxy.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

try:  # pragma: no cover - Linux is the target platform
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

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


SOLVER_ENV = "USE_SOLVER"
SOLVER_FLARESOLVERR = "flaresolverr"
SOLVER_BYPARR = "byparr"


def solver_kind() -> str:
    """Return the configured solver backend (``flaresolverr`` by default)."""
    value = str(os.environ.get(SOLVER_ENV) or "").strip().casefold()
    if value == SOLVER_BYPARR:
        return SOLVER_BYPARR
    if value in ("", SOLVER_FLARESOLVERR, "flaresolver"):
        return SOLVER_FLARESOLVERR
    return SOLVER_FLARESOLVERR


def solver_default_url() -> str:
    """Return the default API endpoint for the configured solver backend."""
    if solver_kind() == SOLVER_BYPARR:
        return "http://byparr:8191/v1"
    return "http://flaresolverr:8191/v1"


def _proxy_headers_from_config(config: Mapping[str, Any]) -> Dict[str, str]:
    headers: Dict[str, str] = {}
    server = str(config.get("url") or "").strip()
    if not server:
        return headers
    headers["X-Proxy-Server"] = server
    username = config.get("username")
    if username:
        headers["X-Proxy-Username"] = str(username)
    password = config.get("password")
    if password:
        headers["X-Proxy-Password"] = str(password)
    return headers


def solver_proxy_headers(proxy: Optional[str]) -> Dict[str, str]:
    """Return Byparr per-request ``X-Proxy-*`` headers for *proxy*."""
    config = solver_proxy_config(proxy) or {}
    return _proxy_headers_from_config(config)


def _sanitize_byparr_headers(headers: Mapping[str, str]) -> Dict[str, str]:
    """Drop proxy credentials that Byparr would ignore without a server.

    Byparr only applies ``X-Proxy-Username``/``X-Proxy-Password`` together
    with ``X-Proxy-Server``; sending them alone leaks credentials for no
    effect.
    """
    cleaned = dict(headers)
    server = str(cleaned.get("X-Proxy-Server") or "").strip()
    if not server:
        cleaned.pop("X-Proxy-Server", None)
        cleaned.pop("X-Proxy-Username", None)
        cleaned.pop("X-Proxy-Password", None)
    else:
        cleaned["X-Proxy-Server"] = server
    return cleaned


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


def note_response(url: str, status: Optional[int],
                  proxy: Optional[str] = None) -> int:
    """Drop stored clearance/cookie entries after repeated 401/403 failures."""
    from .cookies import default_store

    return default_store().note_response(url, status, proxy)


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


# ---------------------------------------------------------------------------
# Request queue, slot locking and idle named-session cleanup
# ---------------------------------------------------------------------------

MAX_CONCURRENCY_ENV = "FLARESOLVERR_MAX_CONCURRENCY"
QUEUE_TIMEOUT_ENV = "FLARESOLVERR_QUEUE_TIMEOUT_MS"
LOCK_DIR_ENV = "XSCRAPE_FLARESOLVERR_LOCK_DIR"
SESSION_IDLE_ENV = "FLARESOLVERR_SESSION_IDLE_SECONDS"

DEFAULT_MAX_CONCURRENCY = 1
DEFAULT_QUEUE_TIMEOUT_MS = 120000
DEFAULT_SESSION_IDLE_SECONDS = 300.0


def _env_int(name: str, default: int, minimum: int = 0,
             maximum: Optional[int] = None) -> int:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        value = int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return default
    value = max(minimum, value)
    if maximum is not None:
        value = min(maximum, value)
    return value


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return default


def _lock_root() -> Path:
    configured = os.environ.get(LOCK_DIR_ENV)
    if configured and configured.strip():
        root = Path(configured.strip()).expanduser()
        root.mkdir(parents=True, exist_ok=True, mode=0o777)
        return root
    uid = getattr(os, "getuid", lambda: 0)()
    root = Path(tempfile.gettempdir()) / f"xscrape-flaresolverr-{uid}"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    return root


def _open_lock(path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle = os.open(str(path), os.O_CREAT | os.O_RDWR, 0o666)
    try:
        os.chmod(path, 0o666)
    except OSError:
        pass
    return handle


def _try_flock(handle: int) -> bool:
    if fcntl is None:  # pragma: no cover - non-Unix fallback
        return True
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except (BlockingIOError, OSError):
        return False


def _release_lock(handle: Optional[int]) -> None:
    if handle is None:
        return
    try:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)


def _acquire_lock(path: Path, deadline: float) -> Optional[int]:
    while True:
        handle = _open_lock(path)
        if _try_flock(handle):
            return handle
        os.close(handle)
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.05)


def _try_acquire_lock(path: Path) -> Optional[int]:
    handle = _open_lock(path)
    if _try_flock(handle):
        return handle
    os.close(handle)
    return None


def _acquire_slot(deadline: float) -> Optional[int]:
    root = _lock_root()
    limit = _env_int(MAX_CONCURRENCY_ENV, DEFAULT_MAX_CONCURRENCY, 1, 64)
    while True:
        for index in range(limit):
            handle = _try_acquire_lock(root / f"slot-{index}.lock")
            if handle is not None:
                return handle
        if time.monotonic() >= deadline:
            return None
        time.sleep(0.05)


def _endpoint_key(endpoint: str) -> str:
    return hashlib.sha1(endpoint.strip().encode("utf-8")).hexdigest()[:16]


def _session_key(endpoint: str, session: str) -> str:
    return hashlib.sha1(session.encode("utf-8")).hexdigest()[:16]


def _session_paths(endpoint: str, session: str):
    directory = _lock_root() / "sessions"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    stem = f"{_endpoint_key(endpoint)}-{_session_key(endpoint, session)}"
    return directory / f"{stem}.lock", directory / f"{stem}.json"


def _read_state(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _write_state(path: Path, data: Dict[str, Any]) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def _touch_session(endpoint: str, session: str, state_path: Path) -> None:
    _write_state(state_path, {
        "endpoint": endpoint,
        "session": session,
        "last_used": time.time(),
    })


def _raw_post(endpoint: str, payload: Dict[str, Any],
              timeout: float,
              headers: Optional[Mapping[str, str]] = None) -> Optional[Dict[str, Any]]:
    """POST one API call directly (no queue/lock management)."""
    request_headers = dict(headers or {})
    request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(
        endpoint, data=json.dumps(payload).encode("utf-8"),
        headers=request_headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read().decode("utf-8", "replace"))
        except (OSError, ValueError, TypeError):
            return None
    except (OSError, ValueError, urllib.error.URLError):
        return None
    return data if isinstance(data, dict) else None


def cleanup_idle_sessions(endpoint: str,
                          exclude_session: Optional[str] = None) -> List[str]:
    """Destroy tracked named sessions idle longer than the TTL.

    The caller is expected to hold a solver slot.  State files are written
    only for named sessions used through :func:`flaresolverr_post`; unrelated
    FlareSolverr sessions are never touched.  Returns the destroyed names.
    """
    idle = _env_float(SESSION_IDLE_ENV, DEFAULT_SESSION_IDLE_SECONDS)
    if not endpoint or idle <= 0:
        return []
    directory = _lock_root() / "sessions"
    if not directory.is_dir():
        return []
    prefix = _endpoint_key(endpoint)
    now = time.time()
    destroyed: List[str] = []
    for state_path in sorted(directory.glob(f"{prefix}-*.json")):
        state = _read_state(state_path)
        if not state:
            continue
        session = str(state.get("session") or "").strip()
        if not session or session == exclude_session:
            continue
        if state.get("endpoint") != endpoint:
            continue
        try:
            last_used = float(state.get("last_used") or 0)
        except (TypeError, ValueError):
            last_used = 0.0
        if now - last_used < idle:
            continue
        lock_path = state_path.with_suffix(".lock")
        handle = _try_acquire_lock(lock_path)
        if handle is None:
            # Another request is using this session right now.
            continue
        try:
            state = _read_state(state_path)
            if not state:
                continue
            try:
                last_used = float(state.get("last_used") or 0)
            except (TypeError, ValueError):
                last_used = 0.0
            if time.time() - last_used < idle:
                continue
            listed = _raw_post(endpoint, {"cmd": "sessions.list"}, timeout=5)
            if isinstance(listed, dict) and str(
                    listed.get("status") or "").casefold() == "ok":
                sessions = listed.get("sessions") or []
                if session in sessions:
                    _raw_post(endpoint, {
                        "cmd": "sessions.destroy",
                        "session": session,
                    }, timeout=10)
                    destroyed.append(session)
                try:
                    state_path.unlink()
                except OSError:
                    pass
        finally:
            _release_lock(handle)
    return destroyed


_PROXY_ERROR_CODES = (
    "ERR_NO_SUPPORTED_PROXIES",
    "ERR_PROXY_CONNECTION_FAILED",
    "ERR_TUNNEL_CONNECTION_FAILED",
    "ERR_PROXY_AUTH_REQUESTED",
    "ERR_PROXY_AUTH_UNSUPPORTED",
)


def solver_proxy_error(data: Optional[Dict[str, Any]]) -> Optional[str]:
    """Return a proxy error code when the solver returned a Chrome error page.

    FlareSolverr can answer ``status: ok`` with a 200 solution whose body is
    the Chromium error page (for example ``ERR_NO_SUPPORTED_PROXIES`` when a
    proxy configuration is unsupported).  Callers must not mistake that for a
    solved page or a "challenge not detected" result.
    """
    if not isinstance(data, dict):
        return None
    solution = data.get("solution")
    if not isinstance(solution, dict):
        return None
    body = str(solution.get("response") or "")
    if not body:
        return None
    for code in _PROXY_ERROR_CODES:
        if code in body:
            return code
    return None


def normalize_solver_response(data: Optional[Dict[str, Any]]
                              ) -> Optional[Dict[str, Any]]:
    """Turn a Chromium proxy-error solution into an explicit solver error."""
    code = solver_proxy_error(data)
    if not data or not code:
        return data
    normalized = dict(data)
    normalized["status"] = "error"
    normalized["message"] = (
        "solver proxy failed ({})".format(code))
    return normalized


def flaresolverr_post(endpoint: str, payload: Dict[str, Any],
                      timeout: float,
                      headers: Optional[Mapping[str, str]] = None
                      ) -> Optional[Dict[str, Any]]:
    """Send a queued, session-safe FlareSolverr or Byparr API request.

    At most ``FLARESOLVERR_MAX_CONCURRENCY`` requests (default 1) run at once
    across processes sharing the lock directory.  Requests wait up to
    ``FLARESOLVERR_QUEUE_TIMEOUT_MS`` for a slot.  Named sessions are also
    locked so two requests never navigate the same browser tab concurrently,
    and idle tracked sessions are destroyed when later requests run.  In
    Byparr mode sessions are ignored, the JSON ``proxy`` block is translated
    into ``X-Proxy-*`` headers, and only GET requests are sent.
    """
    if not endpoint or not isinstance(payload, dict):
        return None
    endpoint = str(endpoint).strip()
    if not endpoint:
        return None
    kind = solver_kind()
    request_headers = dict(headers or {})
    request_payload = payload
    cmd = str(payload.get("cmd") or "")
    if kind == SOLVER_BYPARR:
        # Byparr is stateless and only implements GET solves.
        if cmd != "request.get":
            return None
        request_payload = dict(payload)
        proxy_block = request_payload.pop("proxy", None)
        request_payload.pop("session", None)
        if not request_headers and isinstance(proxy_block, dict):
            request_headers = _proxy_headers_from_config(proxy_block)
        request_headers = _sanitize_byparr_headers(request_headers)
        cmd = str(request_payload.get("cmd") or "")
    else:
        request_payload = dict(payload)
    session = str(request_payload.get("session") or "").strip()
    queue_timeout = _env_int(
        QUEUE_TIMEOUT_ENV, DEFAULT_QUEUE_TIMEOUT_MS, 0) / 1000.0
    deadline = time.monotonic() + queue_timeout

    session_handle: Optional[int] = None
    slot_handle: Optional[int] = None
    state_path: Optional[Path] = None
    if session:
        session_lock, state_path = _session_paths(endpoint, session)
        session_handle = _acquire_lock(session_lock, deadline)
        if session_handle is None:
            return None
    try:
        slot_handle = _acquire_slot(deadline)
        if slot_handle is None:
            return None
        try:
            if kind != SOLVER_BYPARR and cmd in ("request.get", "request.post"):
                cleanup_idle_sessions(endpoint, exclude_session=session or None)
            if request_headers:
                data = _raw_post(
                    endpoint, request_payload, timeout,
                    headers=request_headers)
            else:
                data = _raw_post(endpoint, request_payload, timeout)
        finally:
            _release_lock(slot_handle)
            slot_handle = None

        if session and state_path is not None:
            if cmd == "sessions.destroy":
                try:
                    state_path.unlink()
                except OSError:
                    pass
            elif cmd == "sessions.create":
                if isinstance(data, dict) and str(
                        data.get("status") or "").casefold() == "ok":
                    _touch_session(endpoint, session, state_path)
            elif cmd in ("request.get", "request.post"):
                _touch_session(endpoint, session, state_path)
        return normalize_solver_response(data)
    finally:
        _release_lock(slot_handle)
        _release_lock(session_handle)


# ---------------------------------------------------------------------------
# Named-session lifecycle shared by script scrapers and yt-dlp plugins
# ---------------------------------------------------------------------------

_SESSION_FAILURE_TOKENS = (
    "invalid session id",
    "session deleted",
    "session not found",
    "session invalid",
    "browser has closed",
    "tab crashed",
    "cannot connect to chrome",
    "chrome not reachable",
    "unable to receive message from renderer",
    "disconnected",
    "connection refused",
    "no such session",
)


def session_failed(data: Optional[Dict[str, Any]]) -> bool:
    """Return True when FlareSolverr reports a broken browser/session."""
    if not isinstance(data, dict):
        return False
    if str(data.get("status") or "").casefold() == "ok":
        return False
    message = str(data.get("message") or "").casefold()
    return any(token in message for token in _SESSION_FAILURE_TOKENS)


def _session_list(endpoint: str, post, timeout: float) -> List[str]:
    listed = post(endpoint, {"cmd": "sessions.list"}, timeout)
    if not isinstance(listed, dict):
        return []
    if str(listed.get("status") or "").casefold() != "ok":
        return []
    sessions = listed.get("sessions")
    return list(sessions) if isinstance(sessions, list) else []


def ensure_session(endpoint: str, session: Optional[str],
                   proxy: Optional[str] = None, *, recreate: bool = False,
                   post=None, list_timeout: float = 10,
                   create_timeout: float = 15,
                   destroy_timeout: float = 15) -> Optional[str]:
    """Reuse a named FlareSolverr session, creating it when needed.

    With ``recreate`` the session is destroyed first so a dead browser or tab
    is replaced.  A concurrent create of the same name is tolerated by listing
    the sessions again before giving up.  ``post`` defaults to
    :func:`flaresolverr_post` and can be supplied by callers or tests that wrap
    the queue.
    """
    endpoint = str(endpoint or "").strip()
    session = str(session or "").strip()
    if not endpoint or not session or solver_kind() == SOLVER_BYPARR:
        return None
    post = post or flaresolverr_post
    if recreate:
        post(endpoint, {"cmd": "sessions.destroy", "session": session},
             destroy_timeout)
    elif session in _session_list(endpoint, post, list_timeout):
        return session
    create: Dict[str, Any] = {
        "cmd": "sessions.create",
        "session": session,
    }
    apply_solver_proxy(create, proxy)
    data = post(endpoint, create, create_timeout)
    if isinstance(data, dict) and str(
            data.get("status") or "").casefold() == "ok":
        return session
    if session in _session_list(endpoint, post, list_timeout):
        return session
    return None


def request_with_session(endpoint: str, payload: Dict[str, Any],
                         timeout: float, *, session: Optional[str] = None,
                         proxy: Optional[str] = None, post=None,
                         list_timeout: float = 10,
                         create_timeout: float = 15,
                         destroy_timeout: float = 15
                         ) -> Optional[Dict[str, Any]]:
    """Send a request through a reusable named session when one is given.

    The session is created or reused first; a broken session reported by
    FlareSolverr is recreated once and the request retried.  If no session can
    be established, the request still runs once without a session.
    """
    if not endpoint or not isinstance(payload, dict):
        return None
    post = post or flaresolverr_post
    request_payload = dict(payload)
    if solver_kind() == SOLVER_BYPARR:
        request_payload.pop("session", None)
        proxy_block = request_payload.pop("proxy", None)
        request_headers = solver_proxy_headers(proxy)
        if not request_headers and isinstance(proxy_block, dict):
            request_headers = _proxy_headers_from_config(proxy_block)
        request_headers = _sanitize_byparr_headers(request_headers)
        if request_headers:
            return post(endpoint, request_payload, timeout,
                        headers=request_headers)
        return post(endpoint, request_payload, timeout)
    if proxy:
        apply_solver_proxy(request_payload, proxy)
    chosen = str(session or request_payload.get("session") or "").strip()
    if chosen:
        chosen = ensure_session(
            endpoint, chosen, proxy, post=post,
            list_timeout=list_timeout, create_timeout=create_timeout,
            destroy_timeout=destroy_timeout) or ""
        if chosen:
            request_payload["session"] = chosen
        else:
            request_payload.pop("session", None)
    data = post(endpoint, request_payload, timeout)
    if chosen and session_failed(data):
        recreated = ensure_session(
            endpoint, chosen, proxy, recreate=True, post=post,
            list_timeout=list_timeout, create_timeout=create_timeout,
            destroy_timeout=destroy_timeout)
        if recreated:
            request_payload["session"] = recreated
        else:
            request_payload.pop("session", None)
        data = post(endpoint, request_payload, timeout)
    return data

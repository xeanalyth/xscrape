# SPDX-License-Identifier: AGPL-3.0-or-later
"""Persistent cookie store shared by xscrape Stash script scrapers.

Stash runs each script scraper in a fresh process, so cookies received during
one scrape are normally lost.  This module keeps a small JSON cookie jar on the
mounted Stash config volume and exports it as a Netscape cookie file, which can
be handed to yt-dlp through ``--cookies``.

Priority order:

1. an explicit ``--cookies`` value passed to a scraper;
2. ``<SITE>_COOKIE`` / ``<SITE>_COOKIES`` environment variables;
3. the persisted store;
4. cookies harvested from responses.

Only self-issued cookies are harvested from ordinary responses.  Challenge
cookies that are bound to the client IP and User-Agent (``cf_clearance`` and
friends) are accepted from an explicit environment override or a configured
solver.  A solver solution stores its cookies with the solver's User-Agent and
an egress key, so :meth:`CookieStore.bound_header` can replay them through the
same proxy route without leaking a stale clearance into another request.

The store directory defaults to ``_xscrape_shared/.state/cookies`` and can be
overridden with ``XSCRAPE_COOKIE_DIR``.  Files are written with ``0600``
permissions and the directory with ``0700``.  Never log or commit them.
"""

from __future__ import annotations

import contextlib
import http.cookies
import json
import os
import re
import time
import urllib.parse
from email.utils import mktime_tz, parsedate_tz
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

try:  # pragma: no cover - the repository targets Linux
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]

DIR_ENV = "XSCRAPE_COOKIE_DIR"
TTL_ENV = "XSCRAPE_COOKIE_TTL_DAYS"
DEFAULT_TTL_DAYS = 30.0
STORE_FILENAME = "cookies.json"
NETSCAPE_FILENAME = "cookies.txt"
LOCK_FILENAME = ".cookies.lock"

SOURCE_ENV = "env"
SOURCE_RESPONSE = "response"
SOURCE_SOLVER = "solver"

# Cookies an anti-bot service binds to the egress IP and User-Agent.  They are
# useful when an operator pastes a verified header, but reusing a harvested
# value after the proxy or browser profile changes only produces confusing
# failures.  Accept them from an explicit override, never from a response.
BOUND_COOKIE_PREFIXES = (
    "cf_clearance",
    "__cf_bm",
    "cf_chl_",
    "__ddg",
    "_ddg",
    "datadome",
)

Key = Tuple[str, bool, str, str]


def _now() -> float:
    return time.time()


def _ttl_days(value: Optional[float]) -> float:
    if value is not None:
        return max(0.0, float(value))
    configured = os.environ.get(TTL_ENV)
    if configured:
        try:
            return max(0.0, float(configured))
        except ValueError:
            pass
    return DEFAULT_TTL_DAYS


def store_dir() -> Path:
    """Return the configured cookie directory."""
    configured = os.environ.get(DIR_ENV)
    if configured and configured.strip():
        return Path(configured.strip()).expanduser()
    return Path(__file__).resolve().parents[1] / ".state" / "cookies"


@contextlib.contextmanager
def _locked(directory: Path) -> Iterator[None]:
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.suppress(OSError):
        os.chmod(directory, 0o700)
    lock_path = directory / LOCK_FILENAME
    handle = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_UN)
        os.close(handle)


def _atomic_write(path: Path, text: str, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(".{}.{}.tmp".format(path.name, os.getpid()))
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def _key(entry: Dict[str, Any]) -> Key:
    return (
        str(entry.get("domain", "")).lower().lstrip("."),
        bool(entry.get("host_only")),
        str(entry.get("path") or "/"),
        str(entry.get("name", "")),
    )


def _read_entries(directory: Path) -> List[Dict[str, Any]]:
    path = directory / STORE_FILENAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    cookies = payload.get("cookies") if isinstance(payload, dict) else payload
    if not isinstance(cookies, list):
        return []
    entries = []
    for item in cookies:
        if isinstance(item, dict) and item.get("name") and item.get("domain"):
            entries.append(item)
    return entries


def _write_entries(directory: Path, entries: List[Dict[str, Any]]) -> None:
    entries = sorted(entries, key=lambda item: (
        str(item.get("domain", "")), str(item.get("path", "/")),
        str(item.get("name", ""))))
    payload = {"version": 1, "updated": int(_now()), "cookies": entries}
    _atomic_write(
        directory / STORE_FILENAME,
        json.dumps(payload, indent=1, sort_keys=True) + "\n")


def _inside_path(request_path: str, cookie_path: str) -> bool:
    request_path = request_path or "/"
    cookie_path = cookie_path or "/"
    if request_path == cookie_path:
        return True
    if not request_path.startswith(cookie_path):
        return False
    return cookie_path.endswith("/") or request_path[len(cookie_path)] == "/"


def _domain_matches(host: str, domain: str, host_only: bool) -> bool:
    host = host.lower().strip(".")
    domain = domain.lower().strip(".")
    if not host or not domain:
        return False
    if host_only:
        return host == domain
    return host == domain or host.endswith("." + domain)


def _is_live(entry: Dict[str, Any], now: Optional[float] = None) -> bool:
    expires = entry.get("expires")
    if expires is None:
        return True
    try:
        return float(expires) > (now if now is not None else _now())
    except (TypeError, ValueError):
        return False


def _bound(name: str) -> bool:
    folded = str(name or "").casefold()
    return any(folded.startswith(prefix) for prefix in BOUND_COOKIE_PREFIXES)


def _request_parts(url: str) -> Tuple[str, str, str]:
    parts = urllib.parse.urlsplit(url or "")
    return (parts.hostname or "").lower(), parts.path or "/", parts.scheme or ""


def egress_key(proxy: Optional[str]) -> str:
    """Identity of the route a cookie was issued for.

    Challenge cookies are bound to the IP that solved them, so a value solved
    through one proxy must not be replayed through another.  The proxy
    username is kept (different accounts can exit from different IPs) but the
    password is never part of the key.
    """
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


def _parse_expires(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if re.fullmatch(r"-?\d+(?:\.\d+)?", text):
        return float(text)
    parsed = parsedate_tz(text)
    if not parsed:
        return None
    try:
        return float(mktime_tz(parsed))
    except (OverflowError, ValueError):
        return None


def _parse_cookie_header(text: str) -> List[Tuple[str, str]]:
    text = (text or "").strip()
    if not text:
        return []
    parsed: List[Tuple[str, str]] = []
    jar = http.cookies.SimpleCookie()
    try:
        jar.load(text)
        parsed = [(name, morsel.value) for name, morsel in jar.items()]
    except http.cookies.CookieError:
        parsed = []
    if parsed:
        return parsed
    for chunk in text.split(";"):
        name, sep, value = chunk.partition("=")
        if not sep:
            continue
        name = name.strip()
        if not name:
            continue
        parsed.append((name, value.strip().strip('"')))
    return parsed


def _parse_netscape(text: str) -> List[Dict[str, Any]]:
    entries: List[Dict[str, Any]] = []
    for raw in (text or "").splitlines():
        line = raw.rstrip("\r")
        if not line.strip():
            continue
        http_only = False
        if line.startswith("#HttpOnly_"):
            http_only = True
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 7:
            continue
        domain, include_sub, path, secure, expires, name, value = fields[:7]
        domain = domain.strip()
        entries.append({
            "domain": domain.lstrip("."),
            "host_only": include_sub.strip().upper() != "TRUE",
            "path": path or "/",
            "secure": secure.strip().upper() == "TRUE",
            "expires": _parse_expires(expires) or 0.0,
            "name": name.strip(),
            "value": value.strip(),
            "http_only": http_only,
        })
    return entries


def _parse_json(text: str) -> List[Dict[str, Any]]:
    try:
        payload = json.loads(text)
    except (TypeError, ValueError):
        return []
    if isinstance(payload, dict) and isinstance(payload.get("cookies"), list):
        payload = payload["cookies"]
    if isinstance(payload, dict):
        payload = [{"name": key, "value": value}
                   for key, value in payload.items()]
    if not isinstance(payload, list):
        return []
    entries = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("Name")
        value = item.get("value") or item.get("Value")
        if not name:
            continue
        domain = item.get("domain") or item.get("Domain") or ""
        entries.append({
            "domain": str(domain).lstrip("."),
            "host_only": not str(domain).startswith("."),
            "path": item.get("path") or item.get("Path") or "/",
            "secure": bool(item.get("secure") or item.get("Secure")),
            "http_only": bool(item.get("httpOnly") or item.get("HttpOnly")),
            "expires": _parse_expires(
                item.get("expires") or item.get("expiry")
                or item.get("expirationDate") or item.get("Expires")),
            "name": str(name),
            "value": str(value if value is not None else ""),
        })
    return entries


def _parse_seed_text(text: str) -> List[Dict[str, Any]]:
    stripped = (text or "").lstrip()
    if not stripped:
        return []
    if stripped.startswith("# Netscape") or stripped.startswith("# HTTP Cookie File"):
        return _parse_netscape(text)
    if stripped[0] in "[{":
        parsed = _parse_json(text)
        if parsed:
            return parsed
    entries = []
    for name, value in _parse_cookie_header(text):
        entries.append({"name": name, "value": value})
    return entries


class CookieStore:
    """A per-user persistent cookie jar for one or more sites.

    The store is intentionally global: cookies are keyed by domain, so every
    scraper for the same site sees the same jar.  All mutations take an
    exclusive file lock and replace the JSON file atomically.
    """

    def __init__(self, directory: Optional[os.PathLike] = None,
                 ttl_days: Optional[float] = None) -> None:
        self.directory = Path(directory) if directory else store_dir()
        self.ttl_days = ttl_days

    # -- internal ---------------------------------------------------------

    def _ttl(self) -> float:
        return _ttl_days(self.ttl_days)

    def _with_entries(self, mutate) -> bool:
        """Apply *mutate* under the store lock; never fail the scrape."""
        try:
            with _locked(self.directory):
                entries = _read_entries(self.directory)
                updated = mutate(entries)
                if ({_key(item): item for item in updated}
                        != {_key(item): item for item in entries}):
                    _write_entries(self.directory, updated)
            return True
        except OSError:
            # A read-only or missing config volume must not break scraping.
            return False

    # -- reads ------------------------------------------------------------

    def entries(self) -> List[Dict[str, Any]]:
        return _read_entries(self.directory)

    def header(self, url: str) -> Optional[str]:
        """Return a ``Cookie:`` header value for *url*, or ``None``."""
        host, path, scheme = _request_parts(url)
        if not host:
            return None
        now = _now()
        selected = []
        for entry in _read_entries(self.directory):
            if entry.get("binding"):
                # Solver-issued challenge cookies need their exact User-Agent
                # and egress; use bound_header() for those.
                continue
            if not _is_live(entry, now):
                continue
            if entry.get("secure") and scheme != "https":
                continue
            if not _inside_path(path, str(entry.get("path") or "/")):
                continue
            if not _domain_matches(host, str(entry.get("domain") or ""),
                                   bool(entry.get("host_only"))):
                continue
            selected.append(entry)
        if not selected:
            return None
        selected.sort(key=lambda item: (
            len(str(item.get("path") or "/")), str(item.get("name"))),
            reverse=True)
        return "; ".join(
            "{}={}".format(item["name"], item["value"]) for item in selected)

    def bound_header(self, url: str, egress: Optional[str] = None,
                     user_agent: Optional[str] = None
                     ) -> Tuple[Optional[str], Optional[str]]:
        """Return ``(cookie_header, user_agent)`` for solver clearance.

        Only cookies stored by :meth:`solver_solution` for *egress* qualify.
        Pass the returned User-Agent with the header so the site sees the same
        client that solved the challenge.  Returns ``(None, None)`` when no
        matching clearance exists.
        """
        host, path, scheme = _request_parts(url)
        if not host or not egress:
            return None, None
        now = _now()
        selected = []
        bound_ua: Optional[str] = None
        for entry in _read_entries(self.directory):
            binding = entry.get("binding")
            if not isinstance(binding, dict):
                continue
            if str(binding.get("egress") or "") != egress:
                continue
            entry_ua = str(binding.get("user_agent") or "")
            if user_agent and entry_ua and entry_ua != user_agent:
                continue
            if not _is_live(entry, now):
                continue
            if entry.get("secure") and scheme != "https":
                continue
            if not _inside_path(path, str(entry.get("path") or "/")):
                continue
            if not _domain_matches(host, str(entry.get("domain") or ""),
                                   bool(entry.get("host_only"))):
                continue
            selected.append(entry)
            bound_ua = entry_ua or bound_ua
        if not selected:
            return None, None
        selected.sort(key=lambda item: (
            len(str(item.get("path") or "/")), str(item.get("name"))),
            reverse=True)
        header = "; ".join(
            "{}={}".format(item["name"], item["value"]) for item in selected)
        return header, bound_ua or user_agent

    def pairs(self, url: str) -> List[Tuple[str, str]]:
        """Return matching ``(name, value)`` pairs for *url*."""
        header = self.header(url)
        if not header:
            return []
        return _parse_cookie_header(header)

    def cookiefile(self) -> Path:
        """Export the live jar as a Netscape cookie file for yt-dlp."""
        now = _now()
        lines = [
            "# Netscape HTTP Cookie File",
            "# Generated by xscrape; do not edit while Stash is running.",
            "",
        ]
        for entry in _read_entries(self.directory):
            if entry.get("binding"):
                continue
            if not _is_live(entry, now):
                continue
            domain = str(entry.get("domain") or "").lstrip(".")
            include_sub = not bool(entry.get("host_only"))
            if include_sub:
                domain = "." + domain
            prefix = "#HttpOnly_" if entry.get("http_only") else ""
            lines.append("\t".join((
                prefix + domain,
                "TRUE" if include_sub else "FALSE",
                str(entry.get("path") or "/"),
                "TRUE" if entry.get("secure") else "FALSE",
                str(int(float(entry.get("expires") or 0))),
                str(entry.get("name")),
                str(entry.get("value", "")),
            )))
        path = self.directory / NETSCAPE_FILENAME
        try:
            _atomic_write(path, "\n".join(lines) + "\n")
        except OSError:
            pass
        return path

    # -- writes -----------------------------------------------------------

    def seed(self, value: str, url: str, ttl_days: Optional[float] = None,
             source: str = SOURCE_ENV) -> int:
        """Import a cookie header, Netscape file or browser JSON export."""
        if not value or not str(value).strip():
            return 0
        text = str(value).strip()
        if len(text) < 4096:
            try:
                candidate = Path(text).expanduser()
                if candidate.is_file():
                    text = candidate.read_text(
                        encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass
        parsed = _parse_seed_text(text)
        if not parsed:
            return 0
        host, request_path, scheme = _request_parts(url)
        ttl = _ttl_days(ttl_days if ttl_days is not None else self.ttl_days)
        now = _now()
        incoming = []
        for item in parsed:
            name = str(item.get("name") or "")
            if not name:
                continue
            domain = str(item.get("domain") or host).strip().lstrip(".")
            if not domain:
                continue
            expires = item.get("expires")
            if expires is None:
                expires = now + ttl * 86400
            incoming.append({
                "domain": domain,
                "host_only": bool(item.get("host_only", domain == host)),
                "path": str(item.get("path") or "/"),
                "secure": bool(item.get("secure") or scheme == "https"),
                "http_only": bool(item.get("http_only")),
                "expires": float(expires),
                "stored_at": now,
                "source": source,
                "name": name,
                "value": str(item.get("value", "")),
            })
        if not incoming:
            return 0

        def mutate(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            by_key = {_key(entry): entry for entry in entries}
            for entry in incoming:
                key = _key(entry)
                existing = by_key.get(key)
                if (existing and _is_live(existing, now)
                        and existing.get("value") == entry.get("value")):
                    # Re-exporting the same header must not rewrite the file
                    # (and refresh expiry) on every request.
                    continue
                by_key[key] = entry
            return list(by_key.values())

        self._with_entries(mutate)
        return len(incoming)

    def solver_solution(self, url: str, solution: Any,
                        proxy: Optional[str] = None) -> int:
        """Persist cookies from a successful FlareSolverr ``solution``.

        Challenge cookies are stored with the solver's User-Agent and the
        egress identity so :meth:`bound_header` can replay them only through
        the same route.  A later solve for the same host and egress replaces
        the previous solver cookies instead of accumulating stale values.
        """
        if not isinstance(solution, dict):
            return 0
        cookies = solution.get("cookies")
        if not isinstance(cookies, list) or not cookies:
            return 0
        host, request_path, scheme = _request_parts(url)
        if not host:
            return 0
        user_agent = str(solution.get("userAgent") or "").strip()
        if not user_agent:
            # Without the browser's UA the clearance cannot be replayed
            # faithfully, so do not poison the store with an unusable value.
            return 0
        now = _now()
        ttl = self._ttl()
        egress = egress_key(proxy)
        binding = {"egress": egress, "user_agent": user_agent}
        incoming: Dict[Key, Dict[str, Any]] = {}
        for item in cookies:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            if not name:
                continue
            domain_value = str(item.get("domain") or "").strip()
            domain = (domain_value or host).lstrip(".")
            expires = _parse_expires(
                item.get("expires", item.get("expiry")))
            if expires is None or expires <= 0:
                expires = now + ttl * 86400
            elif expires > 10_000_000_000:
                # Some FlareSolverr builds report milliseconds.
                expires = expires / 1000.0
            entry = {
                "domain": domain,
                "host_only": not domain_value.startswith("."),
                "path": str(item.get("path") or request_path or "/"),
                "secure": bool(item.get("secure")) or scheme == "https",
                "http_only": bool(
                    item.get("httpOnly", item.get("http_only"))),
                "expires": float(expires),
                "stored_at": now,
                "source": SOURCE_SOLVER,
                "binding": dict(binding),
                "name": name,
                "value": str(item.get("value", "")),
            }
            incoming[_key(entry)] = entry
        if not incoming:
            return 0

        def mutate(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            kept = []
            for entry in entries:
                entry_binding = entry.get("binding")
                entry_domain = str(entry.get("domain", "")).lower().strip(".")
                same_site = bool(entry_domain) and (
                    _domain_matches(host, entry_domain, False)
                    or _domain_matches(entry_domain, host, False))
                is_old_solver = (
                    isinstance(entry_binding, dict)
                    and same_site
                    and entry_binding.get("egress") == egress)
                if not is_old_solver:
                    kept.append(entry)
            by_key = {_key(entry): entry for entry in kept}
            by_key.update(incoming)
            return list(by_key.values())

        self._with_entries(mutate)
        return len(incoming)

    def seed_from_env(self, names: Sequence[str], url: str,
                      ttl_days: Optional[float] = None) -> Optional[str]:
        """Import the first non-empty environment variable in *names*."""
        for name in names:
            value = os.environ.get(name)
            if value and value.strip():
                self.seed(value, url, ttl_days=ttl_days)
                return value.strip()
        return None

    def update_from_url(
            self,
            url: str,
            set_cookie_headers: Optional[Iterable[str]] = None,
            cookies: Any = None) -> int:
        """Merge response cookies into the store.

        *set_cookie_headers* accepts ``Set-Cookie`` header strings (for
        example ``response.headers.get_all("Set-Cookie")``).  *cookies*
        accepts a mapping or iterable of cookie objects, which covers the
        ``curl_cffi`` session jar.  Cookies bound to the client IP and
        User-Agent are ignored here; seed those explicitly instead.
        """
        host, request_path, scheme = _request_parts(url)
        if not host:
            return 0
        now = _now()
        ttl = self._ttl()
        incoming: Dict[Key, Dict[str, Any]] = {}
        deletions: set = set()

        headers: List[str] = []
        if isinstance(set_cookie_headers, str):
            headers = [set_cookie_headers]
        elif set_cookie_headers:
            headers = [str(item) for item in set_cookie_headers]
        for header in headers:
            jar = http.cookies.SimpleCookie()
            try:
                jar.load(header)
            except http.cookies.CookieError:
                continue
            for name, morsel in jar.items():
                if _bound(name):
                    continue
                max_age = morsel["max-age"]
                if max_age not in (None, ""):
                    try:
                        lifetime = float(max_age)
                    except ValueError:
                        lifetime = 0.0
                    if lifetime <= 0:
                        deletions.add((host, True, request_path, name))
                        continue
                    expires = now + lifetime
                else:
                    expires = _parse_expires(morsel["expires"])
                domain_value = morsel["domain"] or ""
                entry = {
                    "domain": (domain_value or host).lstrip("."),
                    "host_only": not domain_value,
                    "path": morsel["path"] or request_path or "/",
                    "secure": bool(morsel["secure"]) or scheme == "https",
                    "http_only": bool(morsel["httponly"]),
                    "expires": float(expires) if expires else now + ttl * 86400,
                    "stored_at": now,
                    "source": SOURCE_RESPONSE,
                    "name": name,
                    "value": morsel.value,
                }
                incoming[_key(entry)] = entry

        for name, value, meta in _iter_cookies(cookies):
            if not name or _bound(name):
                continue
            entry = {
                "domain": str(meta.get("domain") or host).lstrip("."),
                "host_only": not meta.get("domain"),
                "path": str(meta.get("path") or "/"),
                "secure": bool(meta.get("secure")) or scheme == "https",
                "http_only": bool(meta.get("http_only")),
                "expires": float(meta.get("expires") or (now + ttl * 86400)),
                "stored_at": now,
                "source": SOURCE_RESPONSE,
                "name": str(name),
                "value": str(value),
            }
            incoming[_key(entry)] = entry

        if not incoming and not deletions:
            return 0

        def mutate(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            by_key = {_key(entry): entry for entry in entries}
            for key in deletions:
                by_key.pop(key, None)
                # Deletion also covers domain cookies with the same name.
                for existing in list(by_key):
                    if existing[3] == key[3] and existing[0] == key[0]:
                        by_key.pop(existing, None)
            for key, entry in incoming.items():
                existing = by_key.get(key)
                if not existing or not _is_live(existing, now):
                    by_key[key] = entry
                    continue
                if existing.get("source") == SOURCE_ENV:
                    continue
                if existing.get("value") != entry.get("value"):
                    by_key[key] = entry
            return [entry for entry in by_key.values() if _is_live(entry, now)]

        self._with_entries(mutate)
        return len(incoming)

    def note_response(self, url: str, status: Optional[int],
                      proxy: Optional[str] = None,
                      threshold: int = 2) -> int:
        """Track authentication failures for cookies replayed on *url*.

        A stale solver clearance or imported override otherwise stays in the
        store until it expires.  After *threshold* consecutive 401/403
        responses the matching entries are dropped; a successful response
        clears the counter.  Returns the number of entries dropped.
        """
        if not status:
            return 0
        host, path, scheme = _request_parts(url)
        if not host:
            return 0
        egress = egress_key(proxy)
        failed = int(status) in (401, 403)
        dropped = 0

        def matches(entry: Dict[str, Any]) -> bool:
            if not _is_live(entry):
                return False
            if entry.get("secure") and scheme != "https":
                return False
            if not _inside_path(path, str(entry.get("path") or "/")):
                return False
            if not _domain_matches(host, str(entry.get("domain") or ""),
                                   bool(entry.get("host_only"))):
                return False
            binding = entry.get("binding")
            if isinstance(binding, dict):
                return str(binding.get("egress") or "") == egress
            return True

        def mutate(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            nonlocal dropped
            kept = []
            for entry in entries:
                if not matches(entry):
                    kept.append(entry)
                    continue
                failures = int(entry.get("auth_failures") or 0)
                if not failed:
                    if failures:
                        entry = dict(entry)
                        entry.pop("auth_failures", None)
                    kept.append(entry)
                    continue
                failures += 1
                if failures >= max(1, int(threshold)):
                    dropped += 1
                    continue
                entry = dict(entry)
                entry["auth_failures"] = failures
                kept.append(entry)
            return kept

        entries = self.entries()
        if failed:
            if not any(matches(entry) for entry in entries):
                return 0
        elif not any(entry.get("auth_failures") for entry in entries):
            return 0
        self._with_entries(mutate)
        return dropped

    def clear(self) -> None:
        """Remove the persisted jar and its Netscape export."""
        try:
            with _locked(self.directory):
                for name in (STORE_FILENAME, NETSCAPE_FILENAME):
                    with contextlib.suppress(OSError):
                        os.unlink(self.directory / name)
        except OSError:
            pass


def _iter_cookies(cookies: Any) -> Iterator[Tuple[str, Any, Dict[str, Any]]]:
    if cookies is None:
        return
    if hasattr(cookies, "items"):
        try:
            for name, value in cookies.items():
                yield str(name), value, {}
            return
        except (AttributeError, TypeError):
            pass
    try:
        iterator = iter(cookies)
    except TypeError:
        return
    for item in iterator:
        name = getattr(item, "name", None)
        if name is None and isinstance(item, (tuple, list)) and len(item) >= 2:
            name, value = item[0], item[1]
            yield str(name), value, {}
            continue
        if name is None:
            continue
        expires = getattr(item, "expires", None)
        yield str(name), getattr(item, "value", ""), {
            "domain": getattr(item, "domain", None),
            "path": getattr(item, "path", None),
            "secure": getattr(item, "secure", False),
            "expires": expires,
        }


def default_store() -> CookieStore:
    """Return a store pointing at the current ``XSCRAPE_COOKIE_DIR``."""
    return CookieStore()


def header(url: str) -> Optional[str]:
    """Convenience wrapper for :meth:`CookieStore.header`."""
    return default_store().header(url)


def seed(value: str, url: str, ttl_days: Optional[float] = None) -> int:
    """Convenience wrapper for :meth:`CookieStore.seed`."""
    return default_store().seed(value, url, ttl_days=ttl_days)


def seed_from_env(names: Sequence[str], url: str) -> Optional[str]:
    """Convenience wrapper for :meth:`CookieStore.seed_from_env`."""
    return default_store().seed_from_env(names, url)


def solver_solution(url: str, solution: Any,
                    proxy: Optional[str] = None) -> int:
    """Convenience wrapper for :meth:`CookieStore.solver_solution`."""
    return default_store().solver_solution(url, solution, proxy)


def bound_header(url: str, egress: Optional[str] = None,
                 user_agent: Optional[str] = None
                 ) -> Tuple[Optional[str], Optional[str]]:
    """Convenience wrapper for :meth:`CookieStore.bound_header`."""
    return default_store().bound_header(
        url, egress=egress, user_agent=user_agent)


def update_from_url(url: str, set_cookie_headers: Optional[Iterable[str]] = None,
                    cookies: Any = None) -> int:
    """Convenience wrapper for :meth:`CookieStore.update_from_url`."""
    return default_store().update_from_url(
        url, set_cookie_headers=set_cookie_headers, cookies=cookies)


def cookiefile() -> Path:
    """Convenience wrapper for :meth:`CookieStore.cookiefile`."""
    return default_store().cookiefile()

def note_response(url: str, status: Optional[int],
                  proxy: Optional[str] = None) -> int:
    """Convenience wrapper for :meth:`CookieStore.note_response`."""
    return default_store().note_response(url, status, proxy)

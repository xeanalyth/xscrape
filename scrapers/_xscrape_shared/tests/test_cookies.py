import http.cookiejar
import importlib.util
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "xscrape_cookies", ROOT / "xscrape_common" / "cookies.py")
cookies = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cookies)

URL = "https://www.example.com/watch/1"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv(cookies.DIR_ENV, str(tmp_path / "cookies"))
    return cookies.CookieStore()


def _pairs(header):
    return dict(
        chunk.split("=", 1) for chunk in (header or "").split("; ") if "=" in chunk)


def test_header_filters_by_domain_path_and_secure(store):
    store.seed("alpha=1; beta=2", URL)

    header = store.header(URL)
    assert _pairs(header) == {"alpha": "1", "beta": "2"}
    assert store.header("https://other.example.net/watch/1") is None
    assert store.header("http://www.example.com/watch/1") is None
    assert store.header("https://www.example.com/private") is not None


def test_netscape_domain_cookie_matches_subdomains(store):
    future = int(time.time()) + 3600
    netscape = "\n".join([
        "# Netscape HTTP Cookie File",
        ".example.com\tTRUE\t/\tFALSE\t{}\tshared\t1".format(future),
    ])
    assert store.seed(netscape, URL) == 1
    assert _pairs(store.header("https://api.example.com/x")) == {"shared": "1"}


def test_host_only_cookie_does_not_match_subdomains(store):
    store.seed("only=1", URL)
    assert store.header("https://api.example.com/x") is None


def test_path_restriction_is_enforced(store):
    future = int(time.time()) + 3600
    netscape = "\n".join([
        "# Netscape HTTP Cookie File",
        ".example.com\tTRUE\t/admin\tFALSE\t{}\tadmin\t1".format(future),
    ])
    store.seed(netscape, URL)
    assert store.header("https://www.example.com/admin/panel") is not None
    assert store.header("https://www.example.com/watch/1") is None


def test_environment_seed_wins_over_harvested_response(store):
    store.seed("session=verified", URL)
    store.update_from_url(URL, [
        "session=rotated; Path=/; Max-Age=3600",
        "fresh=1; Path=/; Max-Age=3600",
    ])
    values = _pairs(store.header(URL))
    assert values["session"] == "verified"
    assert values["fresh"] == "1"


def test_bound_cookies_are_not_harvested_but_can_be_seeded(store):
    store.update_from_url(URL, ["cf_clearance=abc; Path=/; Max-Age=3600"])
    assert store.header(URL) is None

    store.seed("cf_clearance=abc", URL)
    assert _pairs(store.header(URL)) == {"cf_clearance": "abc"}


def test_solver_solution_replays_only_on_the_same_egress(store):
    solution = {
        "userAgent": "SolverUA/1.0",
        "cookies": [
            {"name": "cf_clearance", "value": "abc", "domain": ".example.com",
             "path": "/", "secure": True, "expires": time.time() + 3600},
            {"name": "session", "value": "xyz", "domain": "www.example.com",
             "path": "/", "secure": True, "expires": time.time() + 3600},
        ],
    }
    proxy = "http://user:secret@192.0.2.10:3128"
    assert store.solver_solution(URL, solution, proxy) == 2

    header, ua = store.bound_header(URL, cookies.egress_key(proxy))
    assert ua == "SolverUA/1.0"
    assert _pairs(header) == {"cf_clearance": "abc", "session": "xyz"}
    # Ordinary header() never leaks a bound value.
    assert store.header(URL) is None
    # A different proxy must not see the clearance.
    assert store.bound_header(
        URL, cookies.egress_key("http://other:3128")) == (None, None)
    assert store.bound_header(URL, "direct") == (None, None)


def test_solver_solution_replaces_prior_cookies_across_subdomains(store):
    proxy = "http://user:secret@192.0.2.10:3128"
    egress = cookies.egress_key(proxy)
    store.solver_solution(URL, {
        "userAgent": "SolverUA/1.0",
        "cookies": [{"name": "cf_clearance", "value": "old",
                     "domain": ".example.com", "path": "/"}],
    }, proxy)
    store.solver_solution(URL, {
        "userAgent": "SolverUA/2.0",
        "cookies": [{"name": "cf_clearance", "value": "new",
                     "domain": "www.example.com", "path": "/"}],
    }, proxy)
    entries = [
        entry for entry in store.entries()
        if entry.get("name") == "cf_clearance"
    ]
    assert len(entries) == 1
    assert entries[0]["value"] == "new"
    header, ua = store.bound_header(URL, egress)
    assert _pairs(header) == {"cf_clearance": "new"}
    assert ua == "SolverUA/2.0"
    # Solver cookies for a different site are left alone.
    store.solver_solution("https://other.test/watch/1", {
        "userAgent": "SolverUA/1.0",
        "cookies": [{"name": "cf_clearance", "value": "other",
                     "domain": ".other.test", "path": "/"}],
    }, proxy)
    assert _pairs(store.bound_header(URL, egress)[0]) == {"cf_clearance": "new"}
    assert _pairs(store.bound_header(
        "https://other.test/watch/1", egress)[0]) == {"cf_clearance": "other"}


def test_solver_solution_without_user_agent_is_ignored(store):
    solution = {"cookies": [
        {"name": "cf_clearance", "value": "abc", "domain": ".example.com"},
    ]}
    assert store.solver_solution(URL, solution, None) == 0
    assert store.bound_header(URL, "direct") == (None, None)


def test_cookiefile_excludes_bound_cookies(store):
    store.seed("plain=1", URL)
    store.solver_solution(URL, {
        "userAgent": "SolverUA/1.0",
        "cookies": [{"name": "cf_clearance", "value": "abc",
                     "domain": ".example.com", "path": "/"}],
    }, None)
    text = store.cookiefile().read_text()
    assert "plain" in text
    assert "cf_clearance" not in text


def test_max_age_zero_deletes_existing_cookie(store):
    store.update_from_url(URL, ["gone=1; Path=/; Max-Age=3600"])
    assert store.header(URL) is not None

    store.update_from_url(URL, ["gone=; Path=/; Max-Age=0"])
    assert store.header(URL) is None


def test_expired_cookies_are_hidden(store):
    store.seed("stale=1", URL, ttl_days=-1)
    assert store.header(URL) is None


def test_cookiefile_roundtrip_and_permissions(store):
    store.seed("alpha=1; beta=2", URL)
    path = store.cookiefile()

    assert path == store.directory / cookies.NETSCAPE_FILENAME
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.directory.stat().st_mode) == 0o700
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Netscape HTTP Cookie File")

    jar = http.cookiejar.MozillaCookieJar(str(path))
    jar.load(ignore_discard=True, ignore_expires=False)
    assert jar._cookies["www.example.com"]["/"]["beta"].value == "2"


def test_seed_accepts_a_netscape_file(store, tmp_path):
    future = int(time.time()) + 3600
    source = tmp_path / "browser.txt"
    source.write_text(
        "# Netscape HTTP Cookie File\n"
        ".example.com\tTRUE\t/\tFALSE\t{}\tfromfile\t1\n".format(future),
        encoding="utf-8")
    assert store.seed(str(source), URL) == 1
    assert _pairs(store.header(URL)) == {"fromfile": "1"}


def test_malformed_input_is_ignored(store):
    assert store.seed("", URL) == 0
    assert store.seed("not a cookie", URL) == 0
    assert store.header(URL) is None


def test_seed_from_env_uses_the_first_non_empty_variable(store, monkeypatch):
    monkeypatch.setenv("DEMO_COOKIES", "second=1")
    monkeypatch.setenv("DEMO_COOKIE", "first=1")
    value = store.seed_from_env(("DEMO_COOKIE", "DEMO_COOKIES"), URL)
    assert value == "first=1"
    assert _pairs(store.header(URL)) == {"first": "1"}


def test_clear_removes_the_jar(store):
    store.seed("alpha=1", URL)
    store.cookiefile()
    store.clear()
    assert store.header(URL) is None
    assert not (store.directory / cookies.STORE_FILENAME).exists()


def test_concurrent_writers_do_not_lose_cookies(tmp_path):
    directory = tmp_path / "cookies"
    script = (
        "import sys\n"
        "sys.path.insert(0, {root!r})\n"
        "from xscrape_common import cookies\n"
        "store = cookies.CookieStore({directory!r})\n"
        "for index in range(10):\n"
        "    store.seed('{prefix}%d=1' % index, 'https://example.com/')\n"
    )
    env = dict(os.environ)
    env[cookies.DIR_ENV] = str(directory)
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", script.format(
                root=str(ROOT), directory=str(directory), prefix=prefix)],
            env=env)
        for prefix in ("a", "b", "c", "d")
    ]
    for process in processes:
        assert process.wait(timeout=60) == 0

    stored = {
        entry["name"] for entry in cookies.CookieStore(directory).entries()
    }
    assert stored == {"%s%d" % (prefix, index)
                      for prefix in ("a", "b", "c", "d") for index in range(10)}


def test_repeated_auth_failures_drop_stored_cookies(store):
    store.seed("session=stale", URL)
    assert store.note_response(URL, 403) == 0
    assert _pairs(store.header(URL)) == {"session": "stale"}
    assert store.note_response(URL, 401) == 1
    assert store.header(URL) is None


def test_successful_response_resets_auth_failure_count(store):
    store.seed("session=live", URL)
    assert store.note_response(URL, 403) == 0
    assert store.note_response(URL, 200) == 0
    assert store.note_response(URL, 403) == 0
    assert _pairs(store.header(URL)) == {"session": "live"}
    assert store.note_response(URL, 403) == 1
    assert store.header(URL) is None


def test_auth_failures_drop_only_matching_egress_clearance(store):
    proxy = "http://user:secret@192.0.2.10:3128"
    other = "http://user:secret@192.0.2.11:3128"
    store.solver_solution(URL, {
        "userAgent": "SolverUA/1.0",
        "cookies": [{"name": "cf_clearance", "value": "one",
                     "domain": ".example.com", "path": "/"}],
    }, proxy)
    assert store.note_response(URL, 403, other) == 0
    header, _ = store.bound_header(URL, cookies.egress_key(proxy))
    assert _pairs(header) == {"cf_clearance": "one"}
    assert store.note_response(URL, 403, proxy) == 0
    assert store.note_response(URL, 403, proxy) == 1
    header, _ = store.bound_header(URL, cookies.egress_key(proxy))
    assert header is None

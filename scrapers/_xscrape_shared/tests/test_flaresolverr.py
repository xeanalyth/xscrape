import sys
from pathlib import Path

SHARED = Path(__file__).parents[1]
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

from xscrape_common.flaresolverr import (  # noqa: E402
    apply_solver_proxy,
    clearance_headers,
    persist_solution,
    solver_proxy_config,
    normalize_solver_response,
)


def test_solver_proxy_config_plain_host_and_port():
    assert solver_proxy_config("http://193.7.203.105:3128") == {
        "url": "http://193.7.203.105:3128",
    }


def test_solver_proxy_config_splits_credentials():
    assert solver_proxy_config("http://user:p%40ss@proxy.example:3128") == {
        "url": "http://proxy.example:3128",
        "username": "user",
        "password": "p@ss",
    }


def test_solver_proxy_config_maps_remote_dns_schemes():
    assert solver_proxy_config("socks5h://proxy:1080") == {
        "url": "socks5://proxy:1080",
    }
    assert solver_proxy_config("socks4a://proxy:1080") == {
        "url": "socks4://proxy:1080",
    }


def test_solver_proxy_config_empty_and_invalid():
    assert solver_proxy_config(None) is None
    assert solver_proxy_config("   ") is None
    assert solver_proxy_config("not-a-url") is None


def test_apply_solver_proxy_only_when_configured():
    payload = {"cmd": "request.get", "url": "https://example.test/"}
    assert apply_solver_proxy(dict(payload), None) == payload
    assert apply_solver_proxy(dict(payload), "http://proxy:3128") == {
        **payload,
        "proxy": {"url": "http://proxy:3128"},
    }


def test_persist_solution_and_clearance_headers(tmp_path, monkeypatch):
    monkeypatch.setenv("XSCRAPE_COOKIE_DIR", str(tmp_path / "cookies"))
    url = "https://www.example.com/watch/1"
    data = {
        "status": "ok",
        "solution": {
            "userAgent": "SolverUA/1.0",
            "cookies": [{
                "name": "cf_clearance", "value": "abc",
                "domain": ".example.com", "path": "/", "secure": True,
            }],
        },
    }
    proxy = "http://user:pass@192.0.2.10:3128"
    assert persist_solution(url, data, proxy) == 1
    assert clearance_headers(url, proxy) == {
        "Cookie": "cf_clearance=abc",
        "User-Agent": "SolverUA/1.0",
    }
    assert clearance_headers(url, "http://other:3128") == {}


def test_persist_solution_ignores_failed_solve(tmp_path, monkeypatch):
    monkeypatch.setenv("XSCRAPE_COOKIE_DIR", str(tmp_path / "cookies"))
    url = "https://www.example.com/watch/1"
    assert persist_solution(url, {"status": "error"}) == 0
    assert clearance_headers(url, None) == {}


def test_flaresolverr_posts_are_queued_across_calls(tmp_path, monkeypatch):
    import threading
    import time
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_MAX_CONCURRENCY", "1")
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "3000")
    state = {"active": 0, "max": 0}
    guard = threading.Lock()

    def fake_raw(endpoint, payload, timeout):
        with guard:
            state["active"] += 1
            state["max"] = max(state["max"], state["active"])
        time.sleep(0.15)
        with guard:
            state["active"] -= 1
        return {"status": "ok"}

    monkeypatch.setattr(fr, "_raw_post", fake_raw)
    results = []

    def worker():
        results.append(fr.flaresolverr_post(
            "http://solver:8191/v1",
            {"cmd": "request.get", "url": "https://example.test/"}, 5))

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert [result["status"] for result in results] == ["ok", "ok"]
    assert state["max"] == 1


def test_flaresolverr_queue_timeout_returns_none(tmp_path, monkeypatch):
    import threading
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_MAX_CONCURRENCY", "1")
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "100")
    entered = threading.Event()
    release = threading.Event()

    def fake_raw(endpoint, payload, timeout):
        if payload.get("url") == "https://example.test/hold":
            entered.set()
            release.wait(3)
        return {"status": "ok"}

    monkeypatch.setattr(fr, "_raw_post", fake_raw)
    holder = threading.Thread(target=lambda: fr.flaresolverr_post(
        "http://solver:8191/v1",
        {"cmd": "request.get", "url": "https://example.test/hold"}, 5))
    holder.start()
    assert entered.wait(2)
    try:
        assert fr.flaresolverr_post(
            "http://solver:8191/v1",
            {"cmd": "request.get", "url": "https://example.test/wait"}, 5
        ) is None
    finally:
        release.set()
        holder.join(5)


def test_idle_named_session_is_destroyed_on_next_request(tmp_path, monkeypatch):
    import time
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_MAX_CONCURRENCY", "2")
    monkeypatch.setenv("FLARESOLVERR_SESSION_IDLE_SECONDS", "1")
    endpoint = "http://solver:8191/v1"
    calls = []

    def fake_raw(url, payload, timeout):
        calls.append(dict(payload))
        cmd = payload.get("cmd")
        if cmd == "sessions.list":
            return {"status": "ok", "sessions": ["old", "keep", "foreign"]}
        return {"status": "ok", "message": ""}

    monkeypatch.setattr(fr, "_raw_post", fake_raw)
    assert fr.flaresolverr_post(endpoint, {
        "cmd": "sessions.create", "session": "old"}, 5)["status"] == "ok"
    _, old_state = fr._session_paths(endpoint, "old")
    state = fr._read_state(old_state)
    state["last_used"] = time.time() - 10
    fr._write_state(old_state, state)
    calls.clear()

    assert fr.flaresolverr_post(endpoint, {
        "cmd": "request.get", "url": "https://example.test/",
        "session": "keep"}, 5)["status"] == "ok"
    commands = [call.get("cmd") for call in calls]
    assert "sessions.list" in commands
    assert any(call.get("cmd") == "sessions.destroy"
               and call.get("session") == "old" for call in calls)
    assert not any(call.get("session") == "foreign" for call in calls)
    assert not old_state.exists()
    _, keep_state = fr._session_paths(endpoint, "keep")
    assert keep_state.exists()

    # The currently used session is never destroyed while its lock is held.
    assert fr.cleanup_idle_sessions(endpoint) == []


def test_session_state_is_removed_after_destroy(tmp_path, monkeypatch):
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setattr(fr, "_raw_post", lambda *args: {"status": "ok"})
    endpoint = "http://solver:8191/v1"
    fr.flaresolverr_post(endpoint, {"cmd": "sessions.create", "session": "s"}, 5)
    _, state_path = fr._session_paths(endpoint, "s")
    assert state_path.exists()
    fr.flaresolverr_post(endpoint, {"cmd": "sessions.destroy", "session": "s"}, 5)
    assert not state_path.exists()


def test_ytdlp_queue_helper_matches_protocol(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    import xscrape_common.flaresolverr as shared

    helper = Path(__file__).parents[2] / "hqporner" / "yt_dlp_plugins" / "extractor" / "_xscrape_flaresolverr.py"
    spec = importlib.util.spec_from_file_location("solver_queue", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_MAX_CONCURRENCY", "1")
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "1500")
    holder = shared._acquire_slot(shared.time.monotonic() + 1)
    assert holder is not None
    try:
        monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "50")
        assert module.flaresolverr_post(
            "http://solver:8191/v1",
            {"cmd": "request.get", "url": "https://example.test/"}, 5) is None
    finally:
        shared._release_lock(holder)


def test_ytdlp_session_helper_matches_shared_protocol():
    import importlib.util
    from pathlib import Path
    import xscrape_common.flaresolverr as shared

    helper = Path(__file__).parents[2] / "hqporner" / "yt_dlp_plugins" / "extractor" / "_xscrape_flaresolverr.py"
    spec = importlib.util.spec_from_file_location("solver_session", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    shared_calls = []
    module_calls = []

    def shared_post(endpoint, payload, timeout):
        shared_calls.append(payload)
        if payload["cmd"] == "sessions.list":
            return {"status": "ok", "sessions": []}
        if payload["cmd"] == "sessions.create":
            return {"status": "ok"}
        return {"status": "ok", "solution": {"response": "page"}}

    def module_post(endpoint, payload, timeout):
        module_calls.append(payload)
        return shared_post(endpoint, payload, timeout)

    shared.request_with_session(
        "http://solver/v1", {"cmd": "request.get", "url": "https://x.test/"},
        5, session="site-session", post=shared_post)
    shared_cmds = [call["cmd"] for call in shared_calls]
    module.request_with_session(
        "http://solver/v1", {"cmd": "request.get", "url": "https://x.test/"},
        5, session="site-session", post=module_post)
    assert [call["cmd"] for call in module_calls] == shared_cmds
    assert module.session_failed({"status": "error", "message": "tab crashed"})
    assert module.solver_proxy_config(
        "http://user:pass@proxy:3128") == {
            "url": "http://proxy:3128",
            "username": "user",
            "password": "pass",
        }


def test_session_failed_matches_solver_errors():
    from xscrape_common.flaresolverr import session_failed

    assert session_failed({"status": "ok"}) is False
    assert session_failed({"status": "error", "message": "invalid session id"})
    assert session_failed({"status": "error", "message": "tab crashed"})
    assert session_failed({"status": "error", "message": "some other error"}) is False


def test_ensure_session_reuses_an_existing_session():
    from xscrape_common.flaresolverr import ensure_session

    calls = []

    def fake_post(endpoint, payload, timeout):
        calls.append(payload)
        if payload["cmd"] == "sessions.list":
            return {"status": "ok", "sessions": ["site-session"]}
        raise AssertionError("should not create a session")

    assert ensure_session("http://solver/v1", "site-session",
                          post=fake_post) == "site-session"
    assert [call["cmd"] for call in calls] == ["sessions.list"]


def test_ensure_session_creates_with_proxy_and_tolerates_peer_create():
    from xscrape_common.flaresolverr import ensure_session

    calls = []
    responses = [
        {"status": "ok", "sessions": []},
        {"status": "error", "message": "session already exists"},
        {"status": "ok", "sessions": ["site-session"]},
    ]

    def fake_post(endpoint, payload, timeout):
        calls.append(payload)
        return responses.pop(0)

    assert ensure_session(
        "http://solver/v1", "site-session",
        "socks5h://user:p%40ss@proxy.example:1080",
        post=fake_post) == "site-session"
    assert [call["cmd"] for call in calls] == [
        "sessions.list", "sessions.create", "sessions.list"]
    assert calls[1]["proxy"] == {
        "url": "socks5://proxy.example:1080",
        "username": "user",
        "password": "p@ss",
    }


def test_request_with_session_recreates_a_broken_session():
    from xscrape_common.flaresolverr import request_with_session

    calls = []
    responses = [
        {"status": "ok", "sessions": ["site-session"]},
        {"status": "error", "message": "Connection refused"},
        {"status": "ok"},
        {"status": "ok"},
        {"status": "ok", "solution": {"response": "recovered"}},
    ]

    def fake_post(endpoint, payload, timeout):
        calls.append(payload)
        return responses.pop(0)

    data = request_with_session(
        "http://solver/v1",
        {"cmd": "request.get", "url": "https://example.test/"},
        5, session="site-session", post=fake_post)
    assert data["solution"]["response"] == "recovered"
    assert [call["cmd"] for call in calls] == [
        "sessions.list", "request.get",
        "sessions.destroy", "sessions.create", "request.get"]
    assert all("session" not in call or call["session"] == "site-session"
               for call in calls if call["cmd"] != "sessions.list")


def test_request_with_session_runs_without_session_when_create_fails():
    from xscrape_common.flaresolverr import request_with_session

    calls = []

    def fake_post(endpoint, payload, timeout):
        calls.append(payload)
        if payload["cmd"] == "sessions.list":
            return {"status": "ok", "sessions": []}
        if payload["cmd"] == "sessions.create":
            return {"status": "error", "message": "cannot connect to chrome"}
        return {"status": "ok", "solution": {"response": "plain"}}

    data = request_with_session(
        "http://solver/v1",
        {"cmd": "request.get", "url": "https://example.test/"},
        5, session="site-session", post=fake_post)
    assert data["solution"]["response"] == "plain"
    assert [call["cmd"] for call in calls] == [
        "sessions.list", "sessions.create", "sessions.list", "request.get"]
    assert "session" not in calls[-1]


def test_byparr_request_uses_proxy_headers_without_sessions(
        tmp_path, monkeypatch):
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("USE_SOLVER", "byparr")
    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "1000")
    calls = []

    def fake_raw(endpoint, payload, timeout, headers=None):
        calls.append((dict(payload), dict(headers or {})))
        return {"status": "ok", "solution": {"response": "<html/>"}}

    monkeypatch.setattr(fr, "_raw_post", fake_raw)
    endpoint = "http://byparr:8191/v1"
    data = fr.request_with_session(
        endpoint,
        {"cmd": "request.get", "url": "https://example.test/",
         "session": "old", "proxy": {"url": "http://old:1"}},
        5, session="site-session",
        proxy="http://user:p%40ss@proxy.example:3128")
    assert data["solution"]["response"] == "<html/>"
    assert len(calls) == 1
    payload, headers = calls[0]
    assert "session" not in payload
    assert "proxy" not in payload
    assert headers["X-Proxy-Server"] == "http://proxy.example:3128"
    assert headers["X-Proxy-Username"] == "user"
    assert headers["X-Proxy-Password"] == "p@ss"
    assert fr.ensure_session(endpoint, "site-session") is None
    assert fr.flaresolverr_post(
        endpoint, {"cmd": "sessions.list"}, 5) is None


def test_byparr_post_translates_payload_proxy_and_strips_session(
        tmp_path, monkeypatch):
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("USE_SOLVER", "byparr")
    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "1000")
    calls = []

    def fake_raw(endpoint, payload, timeout, headers=None):
        calls.append((dict(payload), dict(headers or {})))
        return {"status": "ok"}

    monkeypatch.setattr(fr, "_raw_post", fake_raw)
    fr.flaresolverr_post(
        "http://byparr:8191/v1",
        {"cmd": "request.get", "url": "https://example.test/",
         "proxy": {"url": "socks5://proxy.example:1080",
                   "username": "u", "password": "p"},
         "session": "ignored"},
        5)
    payload, headers = calls[0]
    assert payload["url"] == "https://example.test/"
    assert "proxy" not in payload and "session" not in payload
    assert headers == {
        "X-Proxy-Server": "socks5://proxy.example:1080",
        "X-Proxy-Username": "u",
        "X-Proxy-Password": "p",
    }


def test_default_solver_url_follows_backend(monkeypatch):
    import xscrape_common.flaresolverr as fr

    monkeypatch.delenv("USE_SOLVER", raising=False)
    assert fr.solver_kind() == "flaresolverr"
    assert fr.solver_default_url() == "http://flaresolverr:8191/v1"
    monkeypatch.setenv("USE_SOLVER", "flaresolverr")
    assert fr.solver_kind() == "flaresolverr"
    assert fr.solver_default_url() == "http://flaresolverr:8191/v1"
    monkeypatch.setenv("USE_SOLVER", "flaresolver")
    assert fr.solver_kind() == "flaresolverr"
    assert fr.solver_default_url() == "http://flaresolverr:8191/v1"
    monkeypatch.setenv("USE_SOLVER", "byparr")
    assert fr.solver_kind() == "byparr"
    assert fr.solver_default_url() == "http://byparr:8191/v1"
    monkeypatch.setenv("USE_SOLVER", "unknown")
    assert fr.solver_kind() == "flaresolverr"


def test_ytdlp_session_helper_supports_byparr_mode(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    helper = Path(__file__).parents[2] / "hqporner" / "yt_dlp_plugins" / "extractor" / "_xscrape_flaresolverr.py"
    spec = importlib.util.spec_from_file_location("solver_byparr", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("USE_SOLVER", "byparr")
    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "1000")
    calls = []

    def fake_raw(endpoint, payload, timeout, headers=None):
        calls.append((dict(payload), dict(headers or {})))
        return {"status": "ok", "solution": {"response": "ok"}}

    monkeypatch.setattr(module, "_raw_post", fake_raw)
    assert module.request_with_session(
        "http://byparr:8191/v1",
        {"cmd": "request.get", "url": "https://x.test/",
         "session": "ignored"},
        5, session="site", proxy="http://proxy.example:3128"
    )["status"] == "ok"
    assert calls[0][0]["url"] == "https://x.test/"
    assert "session" not in calls[0][0]
    assert calls[0][1]["X-Proxy-Server"] == "http://proxy.example:3128"
    assert module.solver_default_url() == "http://byparr:8191/v1"


def test_byparr_rejects_sessions_and_post_requests(tmp_path, monkeypatch):
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("USE_SOLVER", "byparr")
    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "1000")
    calls = []

    def fake_raw(endpoint, payload, timeout, headers=None):
        calls.append(payload)
        return {"status": "ok"}

    monkeypatch.setattr(fr, "_raw_post", fake_raw)
    endpoint = "http://byparr:8191/v1"
    assert fr.flaresolverr_post(
        endpoint, {"cmd": "sessions.create", "session": "s"}, 5) is None
    assert fr.flaresolverr_post(
        endpoint, {"cmd": "request.post", "url": "https://example.test/",
                   "postData": "a=b"}, 5) is None
    assert calls == []


def test_byparr_drops_proxy_credentials_without_server(
        tmp_path, monkeypatch):
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("USE_SOLVER", "byparr")
    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "1000")
    calls = []

    def fake_raw(endpoint, payload, timeout, headers=None):
        calls.append((dict(payload), dict(headers or {})))
        return {"status": "ok"}

    monkeypatch.setattr(fr, "_raw_post", fake_raw)
    fr.flaresolverr_post(
        "http://byparr:8191/v1",
        {"cmd": "request.get", "url": "https://example.test/",
         "proxy": {"username": "lonely", "password": "secret"}},
        5)
    assert "proxy" not in calls[0][0]
    assert calls[0][1] == {}

    fr.flaresolverr_post(
        "http://byparr:8191/v1",
        {"cmd": "request.get", "url": "https://example.test/"}, 5,
        headers={"X-Proxy-Username": "u", "X-Proxy-Password": "p"})
    assert calls[1][1] == {}
    assert fr.solver_proxy_headers("http://proxy.example:3128") == {
        "X-Proxy-Server": "http://proxy.example:3128",
    }
    assert fr.solver_proxy_headers("not-a-url") == {}


def test_byparr_request_with_session_translates_payload_proxy_fallback(
        monkeypatch):
    import xscrape_common.flaresolverr as fr

    monkeypatch.setenv("USE_SOLVER", "byparr")
    calls = []

    def fake_post(endpoint, payload, timeout, headers=None):
        calls.append((dict(payload), dict(headers or {})))
        return {"status": "ok"}

    fr.request_with_session(
        "http://byparr:8191/v1",
        {"cmd": "request.get", "url": "https://example.test/",
         "session": "old",
         "proxy": {"url": "http://proxy.example:3128",
                   "username": "u", "password": "p"}},
        5, session="site-session", post=fake_post)
    payload, headers = calls[0]
    assert "session" not in payload and "proxy" not in payload
    assert headers == {
        "X-Proxy-Server": "http://proxy.example:3128",
        "X-Proxy-Username": "u",
        "X-Proxy-Password": "p",
    }

    fr.request_with_session(
        "http://byparr:8191/v1",
        {"cmd": "request.get", "url": "https://example.test/",
         "proxy": {"url": "http://payload.example:3128"}},
        5, proxy="http://explicit.example:3128", post=fake_post)
    assert calls[1][1] == {
        "X-Proxy-Server": "http://explicit.example:3128",
    }


def test_ytdlp_byparr_helper_rejects_post_and_translates_payload_proxy(
        tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    helper = Path(__file__).parents[2] / "hqporner" / "yt_dlp_plugins" / "extractor" / "_xscrape_flaresolverr.py"
    spec = importlib.util.spec_from_file_location("solver_byparr_reject", helper)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("USE_SOLVER", "byparr")
    monkeypatch.setenv("XSCRAPE_FLARESOLVERR_LOCK_DIR", str(tmp_path / "locks"))
    monkeypatch.setenv("FLARESOLVERR_QUEUE_TIMEOUT_MS", "1000")
    calls = []

    def fake_raw(endpoint, payload, timeout, headers=None):
        calls.append((dict(payload), dict(headers or {})))
        return {"status": "ok"}

    monkeypatch.setattr(module, "_raw_post", fake_raw)
    assert module.flaresolverr_post(
        "http://byparr:8191/v1",
        {"cmd": "request.post", "url": "https://example.test/"}, 5) is None
    assert module.flaresolverr_post(
        "http://byparr:8191/v1",
        {"cmd": "sessions.list"}, 5) is None
    assert calls == []

    module.request_with_session(
        "http://byparr:8191/v1",
        {"cmd": "request.get", "url": "https://example.test/",
         "session": "old",
         "proxy": {"url": "http://proxy.example:3128",
                   "username": "u", "password": "p"}},
        5, session="site")
    payload, headers = calls[0]
    assert "session" not in payload and "proxy" not in payload
    assert headers == {
        "X-Proxy-Server": "http://proxy.example:3128",
        "X-Proxy-Username": "u",
        "X-Proxy-Password": "p",
    }
    assert all(call[0].get("cmd") != "sessions.list" for call in calls)
    assert all(call[0].get("cmd") != "sessions.create" for call in calls)


def test_solver_proxy_error_page_becomes_error():
    data = {
        "status": "ok",
        "message": "Challenge not detected!",
        "solution": {
            "status": 200,
            "response": "<html><body>ERR_NO_SUPPORTED_PROXIES</body></html>",
        },
    }
    normalized = normalize_solver_response(data)
    assert normalized["status"] == "error"
    assert "ERR_NO_SUPPORTED_PROXIES" in normalized["message"]
    # The original payload dictionary is not mutated in place.
    assert data["status"] == "ok"
    assert normalize_solver_response({"status": "ok"})["status"] == "ok"

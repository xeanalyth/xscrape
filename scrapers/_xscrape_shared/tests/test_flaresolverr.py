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

import sys
from pathlib import Path

SHARED = Path(__file__).parents[1]
if str(SHARED) not in sys.path:
    sys.path.insert(0, str(SHARED))

from xscrape_common.flaresolverr import (  # noqa: E402
    apply_solver_proxy,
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

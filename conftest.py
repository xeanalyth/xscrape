import os
import tempfile

import pytest


@pytest.fixture(autouse=True, scope="session")
def isolated_cookie_store():
    """Keep tests from writing into the repository's .state directory."""
    previous = os.environ.get("XSCRAPE_COOKIE_DIR")
    with tempfile.TemporaryDirectory(prefix="xscrape-cookies-") as directory:
        os.environ["XSCRAPE_COOKIE_DIR"] = directory
        try:
            yield directory
        finally:
            if previous is None:
                os.environ.pop("XSCRAPE_COOKIE_DIR", None)
            else:
                os.environ["XSCRAPE_COOKIE_DIR"] = previous


@pytest.fixture(autouse=True)
def default_solver_backend(monkeypatch):
    """Keep tests deterministic regardless of the host solver backend."""
    monkeypatch.setenv("USE_SOLVER", "flaresolverr")

# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for shared image data-URI embedding."""

import base64
import importlib.util
from pathlib import Path

IMAGES = (
    Path(__file__).resolve().parents[1] / "xscrape_common" / "images.py")
SPEC = importlib.util.spec_from_file_location("xscrape_common_images", IMAGES)
images = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(images)

JPEG = b"\xff\xd8\xff\xe0fake-jpeg"
PNG = b"\x89PNG\r\n\x1a\nfake-png"


class FakeResponse:
    def __init__(self, body=JPEG, content_type="image/jpeg", status=200,
                 content_length=None):
        self.content = body
        self.headers = {"Content-Type": content_type}
        if content_length is not None:
            self.headers["Content-Length"] = str(content_length)
        self.status_code = status
        self.closed = False

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, response=None, error=None):
        self.response = response or FakeResponse()
        self.error = error
        self.calls = []
        self.cookies = {"session": "abc"}

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.response


def test_returns_data_uri_and_reuses_session_headers():
    session = FakeSession()
    cache = {}
    value = images.get_image_data_url(
        "/thumb.jpg", session=session, base_url="https://site.test/page",
        headers={"User-Agent": "Test UA"}, referer="https://site.test/page",
        timeout=12, cache=cache)
    assert value == "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
    assert len(session.calls) == 1
    url, kwargs = session.calls[0]
    assert url == "https://site.test/thumb.jpg"
    assert kwargs["timeout"] == 12
    assert kwargs["headers"]["User-Agent"] == "Test UA"
    assert kwargs["headers"]["Referer"] == "https://site.test/page"
    assert kwargs["headers"]["Accept"] == images.IMAGE_ACCEPT
    # Same resolved URL is deduplicated within a scrape run.
    assert images.get_image_data_url(
        "https://site.test/thumb.jpg", session=session, cache=cache) == value
    assert len(session.calls) == 1


def test_client_callable_tuple_payload():
    seen = {}

    def client(url, headers=None, timeout=None):
        seen.update(url=url, headers=headers, timeout=timeout)
        return PNG, "image/png"

    value = images.get_image_data_url(
        "https://cdn.test/a.png", client=client, timeout=5)
    assert value.startswith("data:image/png;base64,")
    assert seen["url"] == "https://cdn.test/a.png"
    assert seen["timeout"] == 5


def test_sniffs_mime_when_header_is_generic():
    session = FakeSession(FakeResponse(
        body=PNG, content_type="application/octet-stream"))
    value = images.get_image_data_url("https://cdn.test/a", session=session)
    assert value.startswith("data:image/png;base64,")


def test_rejects_non_image_content_type():
    session = FakeSession(FakeResponse(
        body=b"<html>nope</html>", content_type="text/html"))
    assert images.get_image_data_url(
        "https://cdn.test/a.jpg", session=session) is None


def test_rejects_http_error_and_failure_without_fallback_url():
    error_session = FakeSession(FakeResponse(status=403))
    assert images.get_image_data_url(
        "https://cdn.test/a.jpg", session=error_session) is None
    failing = FakeSession(error=RuntimeError("blocked"))
    assert images.get_image_data_url(
        "https://cdn.test/a.jpg", session=failing) is None
    assert images.get_image_data_url("https://cdn.test/a.jpg") is None


def test_caps_size_by_header_and_body():
    by_header = FakeSession(FakeResponse(content_length=100))
    assert images.get_image_data_url(
        "https://cdn.test/a.jpg", session=by_header, max_bytes=50) is None
    by_body = FakeSession(FakeResponse(body=JPEG))
    assert images.get_image_data_url(
        "https://cdn.test/a.jpg", session=by_body, max_bytes=4) is None


def test_data_uri_is_preserved_and_cache_stores_failures():
    assert images.get_image_data_url(
        "data:image/png;base64,abc") == "data:image/png;base64,abc"
    assert images.get_image_data_url("data:text/plain,abc") is None

    session = FakeSession(FakeResponse(status=404))
    cache = {}
    assert images.get_image_data_url(
        "https://cdn.test/missing.jpg", session=session, cache=cache) is None
    assert images.get_image_data_url(
        "https://cdn.test/missing.jpg", session=session, cache=cache) is None
    assert len(session.calls) == 1


def test_relative_url_requires_base():
    session = FakeSession()
    assert images.get_image_data_url("/a.jpg", session=session) is None
    assert not session.calls

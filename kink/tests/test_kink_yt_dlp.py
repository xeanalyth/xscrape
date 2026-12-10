import html
import importlib.util
import json
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")
from yt_dlp import YoutubeDL  # noqa: E402

PLUGIN = (
    Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "kink.py"
)
SPEC = importlib.util.spec_from_file_location("kink_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)

SHOOT_URL = "https://www.kink.com/shoot/108524"
VIDEO_LD = {
    "@context": "https://schema.org/",
    "@type": "VideoObject",
    "name": "Test Scene",
    "thumbnailUrl": "https://imgopt02.kink.com/test_blur.jpg",
    "uploadDate": "2026-12-09T08:00:00.000Z",
    "contentUrl": (
        "https://cdnp.kink.com/v2/imagedb/shoots/108524/public/"
        "sfwTrailer/108524_sfwTrailer_high.mp4"
    ),
    "description": "Line one\nLine two   with spaces",
    "duration": "PT53S",
    "actor": [
        {"@type": "Person", "name": "Victoria Voxxx"},
        {"@type": "Person", "name": "Ophelia Fae"},
    ],
}
SETUP = {
    "id": 108524,
    "channelName": "whippedass",
    "isEntitled": False,
    "isSfwTrailer": True,
    "duration": 3497293,
    "title": "Test Scene",
    "video": {"sources": []},
    "trailer": {
        "sources": [
            {
                "quality": "high",
                "url": (
                    "https://cdnp.kink.com/v2/imagedb/shoots/108524/public/"
                    "sfwTrailer/108524_sfwTrailer_high.mp4"
                ),
                "duration": 53000,
                "resolution": 1080,
            },
        ],
    },
    "trackingData": {"tagIds": ["femdom", "bdsm"]},
}

PAGE_HTML = """
<html><head>
<link rel="canonical" href="{url}" />
<script type="application/ld+json">{ld}</script>
</head><body>
<div class="kvjs-container bg-black"
     data-setup="{setup}"></div>
</body></html>
""".format(
    url=SHOOT_URL,
    ld=json.dumps(VIDEO_LD),
    setup=html.escape(json.dumps(SETUP), quote=True),
)


@pytest.mark.parametrize("url", [
    SHOOT_URL,
    "https://www.kinkmen.com/shoot/108500",
    "https://www.kinktrans.com/shoot/108643",
    "https://kink.com/shoot/108524/",
])
def test_valid_url(url):
    assert re.match(plugin.KinkIE._VALID_URL, url)


def test_invalid_url():
    assert not re.match(
        plugin.KinkIE._VALID_URL, "https://www.kink.com/model/1/Test")


def test_extract_trailer(monkeypatch):
    ie = plugin.KinkIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: PAGE_HTML)

    info = ie._real_extract(SHOOT_URL)

    assert info["id"] == "108524"
    assert info["title"] == "Test Scene"
    assert info["description"] == "Line one Line two with spaces"
    assert info["upload_date"] == "20261209"
    # The free trailer is 53 seconds; the scene length is not attached to it.
    assert info["duration"] == 53
    assert info["cast"] == ["Victoria Voxxx", "Ophelia Fae"]
    assert info["tags"] == ["femdom", "bdsm"]
    assert info["uploader"] == "whippedass"
    assert info["age_limit"] == 18
    assert info["formats"][0]["height"] == 1080
    assert info["formats"][0]["url"].endswith("108524_sfwTrailer_high.mp4")


def test_entitled_video_sources(monkeypatch):
    setup = json.loads(json.dumps(SETUP))
    setup["isEntitled"] = True
    setup["isSfwTrailer"] = False
    setup["video"]["sources"] = [
        {"quality": "high", "url": "https://cdnp.kink.com/full_1080.mp4",
         "resolution": 1080},
        {"quality": "low", "url": "https://cdnp.kink.com/full_480.mp4",
         "resolution": 480},
    ]
    page = PAGE_HTML.replace(
        html.escape(json.dumps(SETUP), quote=True),
        html.escape(json.dumps(setup), quote=True),
    )
    ie = plugin.KinkIE(YoutubeDL({"quiet": True, "no_warnings": True}))
    monkeypatch.setattr(ie, "_download_webpage", lambda *a, **k: page)

    info = ie._real_extract(SHOOT_URL)

    assert {fmt["height"] for fmt in info["formats"]} == {480, 1080}
    # A full scene source makes the scene length authoritative.
    assert info["duration"] == 3497

import importlib.util
import re
from pathlib import Path

import pytest

pytest.importorskip("yt_dlp")

PLUGIN = Path(__file__).parents[1] / "yt_dlp_plugins" / "extractor" / "bigvideo.py"
SPEC = importlib.util.spec_from_file_location("bigvideo_yt_dlp", PLUGIN)
plugin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plugin)


def test_valid_urls():
    for url in (
        "https://bigvideo.net/video-jwvJs5efFwC/slug/",
        "https://bigvideo.net/embed/kOIaFYoGuRS",
        "https://bigvideo.net/amp/video-kOIaFYoGuRS/slug/",
    ):
        assert re.match(plugin.BigVideoIE._VALID_URL, url)


def test_playback_data_and_source_url():
    webpage = """
    <script>
    var play_u = "https://www.eporner.com/video-nSUtp8KGBjU/slug/";
    var video_data = '{"video_id":"jwvJs5efFwC","url":"https://www.eporner.com/video-nSUtp8KGBjU/slug/","title":"T"}';
    </script>
    """
    assert plugin._playback_data(webpage)["title"] == "T"
    assert plugin._source_url(webpage, "jwvJs5efFwC") == (
        "https://www.eporner.com/video-nSUtp8KGBjU/slug/")


def test_source_url_falls_back_to_play_u():
    webpage = '<script>var play_u = "https://xhamster.com/videos/x";</script>'
    assert plugin._source_url(webpage, "id") == (
        "https://xhamster.com/videos/x")

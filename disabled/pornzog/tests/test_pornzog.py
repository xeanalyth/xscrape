import importlib.util
import json
from pathlib import Path

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.utils import ExtractorError

PLUGIN = Path(__file__).parents[1] / 'yt_dlp_plugins' / 'extractor' / 'pornzog.py'
SPEC = importlib.util.spec_from_file_location('pornzog', PLUGIN)
pornzog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pornzog)

FIXTURES = Path(__file__).parent / 'fixtures'
VIDEO_HTML = (FIXTURES / 'video.html').read_text(encoding='utf-8')
VIDEO_FILES = json.loads((FIXTURES / 'videofile.json').read_text(encoding='utf-8'))
VIDEO_URL = 'https://pornzog.com/video/27793390/threesome-sensual-tickle-challenge/'
EXPECTED_MEDIA_URL = (
    'https://pornl.com/get_file/1/'
    'e40beff402bba898f8098f7f032e07e91c200eac63/'
    '4023000/4023543/4023543.mp4/?d=120&br=229&ti=1795998574'
)


class FakeURLHandle:
    def __init__(self, url):
        self._url = url

    def geturl(self):
        return self._url


@pytest.fixture
def extractor(monkeypatch):
    ydl = YoutubeDL({'quiet': True, 'no_warnings': True})
    ie = pornzog.PornZogIE(ydl)
    requested = []

    def fake_webpage(url, video_id, *args, **kwargs):
        requested.append(('webpage', url))
        return VIDEO_HTML

    def fake_handle(url, video_id, *args, **kwargs):
        requested.append(('json', url))
        return (
            json.dumps(VIDEO_FILES),
            FakeURLHandle(
                'https://pornl.com/api/videofile.php?'
                'video_id=4023543&lifetime=86400'))

    monkeypatch.setattr(ie, '_download_webpage', fake_webpage)
    monkeypatch.setattr(ie, '_download_webpage_handle', fake_handle)
    return ie, requested


@pytest.mark.parametrize('url', [
    'https://pornzog.com/video/27793390/',
    'https://pornzog.com/video/27793390/threesome-sensual-tickle-challenge/',
    'https://www.pornzog.com/video/27793390/threesome-sensual-tickle-challenge/',
    'https://pornzog.com/embed.php?id=27793390',
    'https://pornzog.com/embed.php?foo=bar&id=27793390',
])
def test_suitable_urls(url):
    assert pornzog.PornZogIE.suitable(url)


@pytest.mark.parametrize('url', [
    'https://pornzog.com/video/',
    'https://pornzog.com/pornstar/laura-erotic/',
    'https://example.com/video/27793390/',
])
def test_unsuitable_urls(url):
    assert not pornzog.PornZogIE.suitable(url)


def test_decodes_provider_url():
    encoded = VIDEO_FILES[0]['video_url']
    assert pornzog._decode_provider_url(encoded) == (
        '/get_file/1/e40beff402bba898f8098f7f032e07e91c200eac63/'
        '4023000/4023543/4023543.mp4/?d=120&br=229&ti=1795998574')


def test_decode_accepts_ascii_homoglyphs():
    encoded = VIDEO_FILES[0]['video_url']
    translated = encoded.translate(str.maketrans({
        '\u0410': 'A', '\u0412': 'B', '\u0421': 'C',
        '\u0415': 'E', '\u041c': 'M',
    }))
    assert pornzog._decode_provider_url(translated) == (
        pornzog._decode_provider_url(encoded))


def test_decode_passes_through_plain_url():
    assert pornzog._decode_provider_url(
        'https://cdn.example/video.mp4') == 'https://cdn.example/video.mp4'
    assert pornzog._decode_provider_url(
        '/get_file/1/video.mp4') == '/get_file/1/video.mp4'


def test_decode_handles_padding():
    # Standard base64 for "/get_file/1" is "L2dldF9maWxlLzE="; the player
    # writes the '=' padding as '~'.
    assert pornzog._decode_provider_url('L2dldF9maWxlLzE~') == '/get_file/1'


def test_extracts_scene(extractor):
    ie, requested = extractor
    info = ie._real_extract(VIDEO_URL)

    assert info['id'] == '27793390'
    assert info['display_id'] == 'threesome-sensual-tickle-challenge'
    assert info['title'] == 'Threesome Sensual Tickle Challenge'
    assert info['webpage_url'] == VIDEO_URL
    assert info['duration'] == 120
    assert info['upload_date'] == '20260603'
    assert info['timestamp'] == 1780506628
    assert info['age_limit'] == 18
    assert info['thumbnail'] == (
        'https://tn1.pornzog.com/media/videos/tmb/027/793/390/1.jpg')
    assert info['uploader'] == 'PornL'
    assert info['uploader_id'] == 'pornl'
    assert info['uploader_url'] == 'https://pornzog.com/search/?site=pornl'
    assert info['cast'] == ['Laura Erotic', 'Bamby Doll']
    assert info['tags'] == [
        'challenge', 'lesbian', 'masturbation', 'sensual', 'tattoo',
        'threesome', 'tickle',
    ]

    assert len(info['formats']) == 1
    fmt = info['formats'][0]
    assert fmt['url'] == EXPECTED_MEDIA_URL
    assert fmt['format_id'] == 'default'
    assert fmt['ext'] == 'mp4'
    assert fmt['http_headers']['Referer'] == (
        'https://pornl.com//embed/4023543/?promo=23760&source=')

    assert requested[0] == ('webpage', VIDEO_URL)
    assert requested[1] == (
        'json',
        'https://pornl.com/api/videofile.php?video_id=4023543&lifetime=86400')


def test_alias_provider_uses_canonical_host(extractor):
    ie, _ = extractor
    ie._download_webpage = lambda *args, **kwargs: VIDEO_HTML.replace(
        'https://pornl.com//embed/4023543/?promo=23760&source=',
        'https://videotxxx.com/embed/21682739/?promo=23760&source=')
    ie._download_webpage_handle = lambda *args, **kwargs: (
        json.dumps(VIDEO_FILES),
        FakeURLHandle(
            'https://txxx.com/api/videofile.php?'
            'video_id=21682739&lifetime=86400'))

    info = ie._real_extract(VIDEO_URL)

    fmt = info['formats'][0]
    assert fmt['url'].startswith('https://txxx.com/get_file/')
    assert fmt['http_headers']['Referer'] == (
        'https://txxx.com/embed/21682739/?promo=23760&source=')


def test_embed_url_uses_canonical_page(extractor):
    ie, requested = extractor
    ie._real_extract('https://pornzog.com/embed.php?id=27793390')
    assert requested[0] == ('webpage', 'https://pornzog.com/video/27793390/')


def test_find_embed_url_skips_ads_and_pornzog_iframe(extractor):
    ie, _ = extractor
    webpage = '''
        <iframe src="https://ads.example/embed/999999/"></iframe>
        <div class="player">
            <div class="fluid-width-video-wrapper">
                <iframe src="https://vxxx.com/embed-1713127/?campaign=10121&amp;source="></iframe>
            </div>
        </div>
        <iframe src="https://pornzog.com/embed.php?id=1713127"></iframe>
    '''
    assert ie._find_embed_url(webpage) == (
        'https://vxxx.com/embed-1713127/?campaign=10121&source=')


def test_extract_formats_multiple(extractor):
    ie, _ = extractor
    encoded = VIDEO_FILES[0]['video_url']
    files = [
        {'format': '_hq.mp4', 'video_url': encoded},
        {'format': '_sd.mp4', 'video_url': encoded},
        {'format': '', 'video_url': ''},
    ]

    formats = ie._extract_formats(
        files, 'vxxx.com', 'https://vxxx.com/embed-1713127/')

    assert [fmt['format_id'] for fmt in formats] == ['hq', 'sd']
    assert formats[0]['preference'] > formats[1]['preference']
    assert formats[0]['url'].startswith('https://vxxx.com/get_file/')


def test_missing_player_raises(extractor):
    ie, _ = extractor
    ie._download_webpage = lambda *args, **kwargs: (
        '<html><head><title>No player</title></head><body></body></html>')

    with pytest.raises(ExtractorError, match='embedded video player'):
        ie._real_extract(VIDEO_URL)


def test_empty_file_list_raises(extractor):
    ie, _ = extractor
    ie._download_webpage_handle = lambda *args, **kwargs: (
        '[]', FakeURLHandle('https://pornl.com/api/videofile.php'))

    with pytest.raises(ExtractorError, match='No downloadable video files'):
        ie._real_extract(VIDEO_URL)


def test_format_labels():
    assert pornzog._format_label('.mp4') == 'default'
    assert pornzog._format_label('_hq.mp4') == 'hq'
    assert pornzog._format_label(['_sd.mp4']) == 'sd'
    assert pornzog._format_preference('hq') == 720
    assert pornzog._format_preference('_1080p') == 1080
    assert pornzog._format_preference('sd') == 480

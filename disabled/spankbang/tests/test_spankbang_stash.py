import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / 'spankbang_scraper.py'
SPEC = importlib.util.spec_from_file_location('spankbang_scraper', SCRAPER)
spankbang = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(spankbang)

FIXTURES = Path(__file__).parent / 'fixtures'
VIDEO_HTML = (FIXTURES / 'stash_video.html').read_text(encoding='utf-8')
SEARCH_HTML = (FIXTURES / 'stash_search.html').read_text(encoding='utf-8')
PERFORMER_HTML = (FIXTURES / 'stash_performer.html').read_text(encoding='utf-8')
CHANNEL_HTML = (FIXTURES / 'stash_channel.html').read_text(encoding='utf-8')
SUGGEST_HTML = (FIXTURES / 'stash_suggest.html').read_text(encoding='utf-8')
CLOUDFLARE_HTML = (FIXTURES / 'cloudflare.html').read_text(encoding='utf-8')
REMOVED_HTML = (FIXTURES / 'video_removed.html').read_text(encoding='utf-8')

VIDEO_URL = (
    'https://spankbang.com/63pfb/video/'
    'thisgirlsucks+riley+reid+loves+to+suck+cock+and+swallow+cum'
)
PERFORMER_URL = 'https://spankbang.com/1f/pornstar/dani+daniels/'
CHANNEL_URL = 'https://spankbang.com/47/channel/vixen/'


def test_parse_scene():
    scene = spankbang.parse_scene(VIDEO_HTML, VIDEO_URL)

    assert scene['title'] == (
        'ThisGirlSucks - Riley Reid loves to suck cock and swallow cum')
    assert scene['details'] == scene['title']
    assert scene['url'] == VIDEO_URL
    assert scene['date'] == '2021-10-15'
    assert scene['image'] == (
        'https://tbi.sb-cd.com/t/10250615/c2/40/w:9999/'
        't6-enh/thisgirlsucks-riley-reid-lov.jpg')
    assert scene['duration'] == 493
    assert scene['studio'] == {
        'name': 'TeamSkeet',
        'url': 'https://spankbang.com/6c/channel/teamskeet/',
    }
    assert scene['performers'] == [{
        'name': 'Riley Reid',
        'url': 'https://spankbang.com/1a/pornstar/riley+reid/',
    }]
    assert [tag['name'] for tag in scene['tags']] == [
        'Gag', 'POV', 'oral', 'Booty', 'Petite', 'Blowjob', 'HD Porn',
        'Handjob', 'teen 18', 'Pornstar',
    ]


def test_parse_scene_list():
    scenes = spankbang.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 3
    first = scenes[0]
    assert first['title'] == '777555333'
    assert first['url'] == 'https://spankbang.com/a5k8a/video/777555333'
    assert first['duration'] == 1080
    assert first['image'].startswith('https://tbi.sb-cd.com/')

    second = scenes[1]
    assert second['title'] == (
        'Alessia and Logan dive into a thrilling game of Strip Twister')
    assert second['studio']['url'] == (
        'https://spankbang.com/jn/channel/lostbetsgames/')


@pytest.mark.parametrize('value,expected', [
    ('ThisGirlSucks - Riley Reid [63pfb] - SpankBang.com - XXX Videos.mp4',
     'ThisGirlSucks - Riley Reid'),
    ('7xazo_ThisGirlSucks - Riley Reid.mp4', 'ThisGirlSucks - Riley Reid'),
    ('Scene [SpankBang]', 'Scene'),
    ('Scene - XXX Videos.mp4', 'Scene'),
    ('Scene.Name.1080p.mp4', 'Scene Name 1080p'),
    ('Ass Traffic Scene.mp4', 'Ass Traffic Scene'),
])
def test_clean_title(value, expected):
    assert spankbang.clean_title(value) == expected


def test_pick_best_scene():
    scenes = spankbang.parse_scene_list(SEARCH_HTML)

    exact = spankbang.pick_best_scene(scenes, '777555333')
    assert exact is scenes[0]

    prefix = spankbang.pick_best_scene(scenes, '777555333 part 2')
    assert prefix is scenes[0]

    assert spankbang.pick_best_scene([], 'anything') is None


def test_parse_performer():
    performer = spankbang.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer['name'] == 'Dani Daniels'
    assert performer['url'] == PERFORMER_URL
    assert performer['image'] == (
        'https://spankbang.com/pornstarimg/f/51-250.jpg')
    assert performer['country'] == 'US'
    assert performer['ethnicity'] == 'Caucasian'
    assert performer['hair_color'] == 'Brunette'
    assert performer['height'] == 165
    assert performer['weight'] == 55
    assert performer['details'].startswith(
        'Dani Daniels, born Kira Lee Orsag')


def test_parse_channel_performer():
    performer = spankbang.parse_performer(CHANNEL_HTML, CHANNEL_URL)

    assert performer['name'] == 'Vixen'
    assert performer['url'] == CHANNEL_URL
    assert performer['image'] == (
        'https://spankbang.com/avatar/250/channel_1187.jpg')
    assert performer['details'].startswith(
        "Vixen.com features the world's finest")


def test_scene_id_and_url_helpers():
    assert spankbang.scene_id_from(VIDEO_URL) == '63pfb'
    assert spankbang.scene_id_from('63pfb') == '63pfb'
    assert spankbang.scene_id_from('https://spankbang.party/7xazo/embed/') == (
        '7xazo')
    assert spankbang.scene_url_from(VIDEO_URL) == (
        'https://spankbang.com/63pfb/video/x')
    assert spankbang.scene_url_from('7xazo') == (
        'https://spankbang.com/7xazo/video/x')

    with pytest.raises(spankbang.ScraperError):
        spankbang.scene_url_from('https://example.com/7xazo/video/x')


def test_performer_url_helpers():
    assert spankbang.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert spankbang.performer_url_from('/47/channel/vixen/') == CHANNEL_URL
    assert spankbang.performer_url_from(
        'https://spankbang.com/ea0e/creator/rileyheaven/'
    ) == 'https://spankbang.com/ea0e/creator/rileyheaven/'

    with pytest.raises(spankbang.ScraperError):
        spankbang.performer_url_from('https://example.com/pornstar/x/')


def test_scene_id_from_filename():
    assert spankbang.scene_id_from_filename(
        'ThisGirlSucks - Riley Reid [63pfb].mp4') == '63pfb'
    assert spankbang.scene_id_from_filename(
        'ThisGirlSucks - Riley Reid [63pfb] - 1080p.mp4') == '63pfb'
    assert spankbang.scene_id_from_filename('63pfb_Title.mp4') == '63pfb'
    assert spankbang.scene_id_from_filename('Title [1080p].mp4') is None
    assert spankbang.scene_id_from_filename('Just a title.mp4') is None


def test_search_performers(monkeypatch):
    monkeypatch.setattr(
        spankbang, 'http_text', lambda *args, **kwargs: SUGGEST_HTML)

    results = spankbang.search_performers('riley')

    assert results[0]['name'] == 'Riley Brooks'
    assert results[0]['url'] == (
        'https://spankbang.com/4hd/pornstar/riley+brooks/')
    assert results[0]['image'] == (
        'https://spankbang.com/pornstarimg/f/5809-150.jpg')


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        spankbang, 'http_text', lambda *args, **kwargs: VIDEO_HTML)

    scene = spankbang.stash_action('sceneByURL', {'url': VIDEO_URL})

    assert scene['title'].startswith('ThisGirlSucks')
    assert scene['performers'][0]['name'] == 'Riley Reid'


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        spankbang, 'http_text', lambda *args, **kwargs: SEARCH_HTML)

    scenes = spankbang.stash_action('sceneByName', {'name': 'riley'})

    assert len(scenes) == 3
    assert scenes[0]['url'].startswith('https://spankbang.com/')


def test_stash_scene_by_fragment_filename_id(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return VIDEO_HTML

    monkeypatch.setattr(spankbang, 'http_text', fake_http)

    scene = spankbang.stash_action('sceneByFragment', {
        'files': [{
            'path': '/data/media/ThisGirlSucks - Riley Reid [63pfb].mp4',
        }],
    })

    assert calls == ['https://spankbang.com/63pfb/video/x']
    assert scene['url'] == VIDEO_URL
    assert scene['date'] == '2021-10-15'


def test_stash_scene_by_fragment_title(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return SEARCH_HTML if '/s/' in url else VIDEO_HTML

    monkeypatch.setattr(spankbang, 'http_text', fake_http)

    scene = spankbang.stash_action('sceneByFragment', {
        'title': '777555333',
    })

    assert any('/s/777555333/' in url for url in calls)
    assert calls[-1] == 'https://spankbang.com/a5k8a/video/x'
    assert scene['title'].startswith('ThisGirlSucks')


def test_stash_scene_by_query_fragment(monkeypatch):
    monkeypatch.setattr(
        spankbang, 'http_text', lambda *args, **kwargs: VIDEO_HTML)

    scene = spankbang.stash_action(
        'sceneByQueryFragment', {'url': VIDEO_URL})

    assert scene['url'] == VIDEO_URL


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        spankbang, 'http_text', lambda *args, **kwargs: PERFORMER_HTML)

    performer = spankbang.stash_action(
        'performerByURL', {'url': PERFORMER_URL})

    assert performer['name'] == 'Dani Daniels'
    assert performer['height'] == 165


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        spankbang, 'http_text', lambda *args, **kwargs: SUGGEST_HTML)

    performers = spankbang.stash_action(
        'performerByName', {'name': 'riley'})

    assert performers[0]['name'] == 'Riley Brooks'
    assert len(performers) >= 2


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        if 'search_bar_suggest' in url:
            return SUGGEST_HTML
        return PERFORMER_HTML.replace('Dani Daniels', 'Riley Brooks')

    monkeypatch.setattr(spankbang, 'http_text', fake_http)

    performer = spankbang.stash_action(
        'performerByFragment', {'name': 'Riley Brooks'})

    assert performer['name'] == 'Riley Brooks'


def test_stash_performer_by_fragment_url(monkeypatch):
    monkeypatch.setattr(
        spankbang, 'http_text', lambda *args, **kwargs: CHANNEL_HTML)

    performer = spankbang.stash_action(
        'performerByFragment', {'url': CHANNEL_URL})

    assert performer['name'] == 'Vixen'


def test_cloudflare_page_is_rejected():
    with pytest.raises(spankbang.ScraperError, match='Cloudflare'):
        spankbang.parse_scene(CLOUDFLARE_HTML, VIDEO_URL)


def test_removed_video_is_rejected():
    with pytest.raises(spankbang.ScraperError, match='removed'):
        spankbang.parse_scene(REMOVED_HTML, VIDEO_URL)


def test_missing_curl_cffi_has_install_hint(monkeypatch):
    monkeypatch.setattr(spankbang, '_curl_cffi_available', lambda: False)

    def fake_urllib(url, proxy=None):
        raise spankbang.ScraperError(spankbang.CLOUDFLARE_ERROR)

    monkeypatch.setattr(spankbang, '_urllib_text', fake_urllib)

    with pytest.raises(spankbang.ScraperError) as error:
        spankbang.http_text(VIDEO_URL)

    assert 'curl_cffi' in str(error.value)


def test_socks_proxy_without_curl_cffi_has_install_hint(monkeypatch):
    monkeypatch.setattr(spankbang, '_curl_cffi_available', lambda: False)

    with pytest.raises(spankbang.ScraperError) as error:
        spankbang.http_text(
            VIDEO_URL, proxy='socks5://127.0.0.1:1080')

    assert 'curl_cffi' in str(error.value)
    assert 'SOCKS' in str(error.value)


def test_yaml_declares_all_actions():
    text = (Path(__file__).parents[1] / 'spankbang.yml').read_text(
        encoding='utf-8')
    for action in (
            'sceneByURL', 'sceneByName', 'sceneByQueryFragment',
            'sceneByFragment', 'performerByURL', 'performerByName',
            'performerByFragment'):
        assert action in text


def test_stash_output_is_json_serialisable():
    scene = spankbang.parse_scene(VIDEO_HTML, VIDEO_URL)
    assert json.loads(json.dumps(scene)) == scene


@pytest.fixture(autouse=True)
def _disable_flaresolverr(monkeypatch):
    """Keep the fallback off unless a test opts in."""
    monkeypatch.setattr(spankbang, 'FLARESOLVERR_URL', '')


def _solution(html, status=200):
    return {'status': 'ok', 'solution': {'status': status, 'response': html}}


def test_flaresolverr_fallback_used_when_challenged(monkeypatch):
    monkeypatch.setattr(spankbang, 'FLARESOLVERR_URL',
                        'http://flaresolverr:8191/v1')
    monkeypatch.setattr(spankbang, '_curl_cffi_available', lambda: True)

    def challenged(url):
        raise spankbang.ScraperError(spankbang.CLOUDFLARE_ERROR)

    seen = {}

    def fake_post(payload, timeout):
        seen['payload'] = payload
        return _solution(VIDEO_HTML)

    monkeypatch.setattr(spankbang, '_curl_cffi_text', challenged)
    monkeypatch.setattr(spankbang, '_flaresolverr_post', fake_post)

    assert spankbang.http_text(VIDEO_URL) == VIDEO_HTML
    assert seen['payload']['url'] == VIDEO_URL
    assert seen['payload']['cmd'] == 'request.get'


def test_flaresolverr_fallback_not_used_when_disabled(monkeypatch):
    monkeypatch.setattr(spankbang, 'FLARESOLVERR_URL', '')
    monkeypatch.setattr(spankbang, '_curl_cffi_available', lambda: True)

    def challenged(url):
        raise spankbang.ScraperError(spankbang.CLOUDFLARE_ERROR)

    monkeypatch.setattr(spankbang, '_curl_cffi_text', challenged)

    with pytest.raises(spankbang.ScraperError, match='Cloudflare'):
        spankbang.http_text(VIDEO_URL)


def test_flaresolverr_passes_configured_proxy(monkeypatch):
    monkeypatch.setattr(spankbang, 'FLARESOLVERR_URL',
                        'http://flaresolverr:8191/v1')
    monkeypatch.setattr(
        spankbang, '_proxy_override',
        'http://user:p%40ss@193.7.203.105:3128')
    captured = {}

    def fake_post(payload, timeout):
        captured.update(payload)
        return _solution(VIDEO_HTML)

    monkeypatch.setattr(spankbang, '_flaresolverr_post', fake_post)

    assert spankbang._flaresolverr_text(VIDEO_URL) == VIDEO_HTML
    assert captured['proxy'] == {
        'url': 'http://193.7.203.105:3128',
        'username': 'user',
        'password': 'p@ss',
    }


def test_flaresolverr_challenge_page_is_rejected(monkeypatch):
    monkeypatch.setattr(spankbang, 'FLARESOLVERR_URL',
                        'http://flaresolverr:8191/v1')
    monkeypatch.setattr(
        spankbang, '_flaresolverr_post',
        lambda payload, timeout: _solution(CLOUDFLARE_HTML))

    with pytest.raises(spankbang.ScraperError, match='Cloudflare'):
        spankbang._flaresolverr_text(VIDEO_URL)


def test_flaresolverr_http_error_is_rejected(monkeypatch):
    monkeypatch.setattr(spankbang, 'FLARESOLVERR_URL',
                        'http://flaresolverr:8191/v1')
    monkeypatch.setattr(
        spankbang, '_flaresolverr_post',
        lambda payload, timeout: _solution('<html></html>', status=403))

    with pytest.raises(spankbang.ScraperError, match='Cloudflare'):
        spankbang._flaresolverr_text(VIDEO_URL)

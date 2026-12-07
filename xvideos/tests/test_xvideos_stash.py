import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / 'xvideos_scraper.py'
SPEC = importlib.util.spec_from_file_location('xvideos_scraper', SCRAPER)
xvideos = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(xvideos)

FIXTURES = Path(__file__).parent / 'fixtures'
VIDEO_HTML = (FIXTURES / 'video_desktop.html').read_text(encoding='utf-8')
SEARCH_HTML = (FIXTURES / 'stash_search.html').read_text(encoding='utf-8')
PERFORMER_HTML = (FIXTURES / 'stash_performer.html').read_text(
    encoding='utf-8')

VIDEO_URL = (
    'https://www.xvideos.com/video.ahltct2658/hsf-straight/0/'
    'ass_traffic_gaping_asshole_for_this_anal_loving_nympho'
)
CANONICAL_URL = (
    'https://www.xvideos.com/video.ahltct2658/'
    'ass_traffic_gaping_asshole_for_this_anal_loving_nympho'
)
PERFORMER_URL = 'https://www.xvideos.com/models/nomi-melone'


def test_parse_scene():
    scene = xvideos.parse_scene(VIDEO_HTML, VIDEO_URL)

    assert scene['title'] == (
        'Ass Traffic Gaping asshole for this anal loving nympho')
    assert scene['details'] == scene['title']
    assert scene['url'] == CANONICAL_URL
    assert scene['date'] == '2015-02-18'
    assert scene['image'] == (
        'https://thumbs-gcore.xvideos-cdn.com/'
        'c85b744e-cf7e-4387-9907-f31c10ab3915/0/xv_8_t.jpg')
    assert scene['duration'] == 909
    assert scene['studio'] == {
        'name': 'Ass Traffic',
        'url': 'https://www.xvideos.com/ass-traffic',
    }
    assert scene['performers'] == [{
        'name': 'Nomi Melone',
        'url': 'https://www.xvideos.com/models/nomi-melone',
    }]
    assert [tag['name'] for tag in scene['tags']] == [
        'anal', 'cumshot', 'hardcore', 'european', 'brunette', 'swallow',
        'toys', 'ass-to-mouth', 'euro', 'anal-sex', 'ass-fuck',
    ]


def test_parse_scene_list():
    scenes = xvideos.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 3
    first = scenes[0]
    assert first['title'] == (
        'Nomi Melone gets anal sex Perfect Gonzo style by Ass Traffic')
    assert first['url'] == (
        'https://www.xvideos.com/video.hdmcuoocfef/'
        'nomi_melone_gets_anal_sex_perfect_gonzo_style_by_ass_traffic')
    assert first['image'].startswith('https://thumb-cdn77.xvideos-cdn.com/')
    assert first['duration'] == 1200
    assert first['studio'] == {
        'name': 'Ass Traffic',
        'url': 'https://www.xvideos.com/ass-traffic',
    }


@pytest.mark.parametrize('value,expected', [
    ('Ass Traffic Gaping asshole [ahltct2658].mp4',
     'Ass Traffic Gaping asshole'),
    ('Ass Traffic Gaping asshole - XVIDEOS.COM - XXX Videos.mp4',
     'Ass Traffic Gaping asshole'),
    ('ahltct2658_Ass Traffic Gaping asshole.mp4',
     'Ass Traffic Gaping asshole'),
    ('Ass Traffic Gaping asshole.mp4',
     'Ass Traffic Gaping asshole'),
    ('Some.Title.1080p.mp4', 'Some Title 1080p'),
])
def test_clean_title(value, expected):
    assert xvideos.clean_title(value) == expected


def test_pick_best_scene():
    scenes = xvideos.parse_scene_list(SEARCH_HTML)

    exact = xvideos.pick_best_scene(
        scenes, 'Nomi Melone gets anal sex Perfect Gonzo style by Ass Traffic')
    assert exact is scenes[0]

    prefix = xvideos.pick_best_scene(
        scenes, 'Nomi Melone gets anal sex Perfect Gonzo style')
    assert prefix is scenes[0]

    assert xvideos.pick_best_scene([], 'anything') is None


def test_parse_performer():
    performer = xvideos.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer['name'] == 'Nomi Melone'
    assert performer['url'] == PERFORMER_URL
    assert performer['image'].startswith(
        'https://profile-cdn77.xvideos-cdn.com/')
    assert performer['aliases'] == (
        'Alesya, Naomi Mellone, Nomi Malone, Nomi Melon')
    assert performer['gender'] == 'Female'
    assert performer['country'] == 'HU'
    assert performer['details'].startswith('Gender: Female\nAge: 36 years old')
    assert 'City: Budapest' in performer['details']


def test_scene_id_and_url_helpers():
    assert xvideos.scene_id_from(VIDEO_URL) == 'ahltct2658'
    assert xvideos.scene_id_from(
        'https://www.xvideos.com/embedframe/ahltct2658') == 'ahltct2658'
    assert xvideos.scene_id_from('ahltct2658') == 'ahltct2658'
    assert xvideos.scene_url_from(VIDEO_URL) == (
        'https://www.xvideos.com/video.ahltct2658/x')
    assert xvideos.scene_url_from(
        'https://www.xvideos.es/video.ahltct2658/_') == (
        'https://www.xvideos.com/video.ahltct2658/x')
    assert xvideos.scene_url_from('47258683') == (
        'https://www.xvideos.com/video47258683/x')

    with pytest.raises(xvideos.ScraperError):
        xvideos.scene_url_from('https://example.com/video.ahltct2658/x')


def test_performer_url_helpers():
    assert xvideos.performer_url_from(PERFORMER_URL) == PERFORMER_URL
    assert xvideos.performer_url_from(
        'https://www.xvideos.com/profiles/nomi-melone') == PERFORMER_URL
    assert xvideos.performer_url_from('nomi-melone') == PERFORMER_URL
    assert xvideos.performer_url_from('Nomi Melone') == PERFORMER_URL

    with pytest.raises(xvideos.ScraperError):
        xvideos.performer_url_from('https://example.com/models/nomi-melone')


def test_scene_id_from_filename():
    assert xvideos.scene_id_from_filename(
        'Ass Traffic Gaping asshole [ahltct2658].mp4') == 'ahltct2658'
    assert xvideos.scene_id_from_filename(
        'ahltct2658_Ass Traffic Gaping asshole.mp4') == 'ahltct2658'
    assert xvideos.scene_id_from_filename(
        '47258683_Ass Traffic Gaping asshole.mp4') == '47258683'
    assert xvideos.scene_id_from_filename(
        'Ass Traffic Gaping asshole.mp4') is None


def test_search_performers(monkeypatch):
    monkeypatch.setattr(
        xvideos, 'http_text', lambda *args, **kwargs: SEARCH_HTML)

    results = xvideos.search_performers('nomi melone')

    assert results[0]['name'] == 'Nomi Melone'
    assert results[0]['url'] == PERFORMER_URL
    assert results[0]['image'].startswith('https://thumb-cdn77')


def test_socks_proxy_fallback_without_curl(monkeypatch):
    monkeypatch.setattr(xvideos.shutil, 'which', lambda name: None)
    monkeypatch.setattr(
        xvideos, '_socks5_text', lambda url, proxy: 'proxy body')

    assert xvideos.http_text(
        VIDEO_URL, proxy='socks5://127.0.0.1:1080') == 'proxy body'


def test_socks_proxy_follows_redirects(monkeypatch):
    responses = iter([
        ('', 301, {'location': '/video.ahltct2658/x'}),
        ('redirected body', 200, {}),
    ])
    calls = []

    def fake_request(url, proxy):
        calls.append(url)
        return next(responses)

    monkeypatch.setattr(xvideos, '_socks5_request', fake_request)

    body = xvideos._socks5_text(
        'https://www.xvideos.com/video.47258683/x',
        'socks5://127.0.0.1:1080',
    )

    assert body == 'redirected body'
    assert calls == [
        'https://www.xvideos.com/video.47258683/x',
        'https://www.xvideos.com/video.ahltct2658/x',
    ]


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(
        xvideos, 'http_text', lambda *args, **kwargs: VIDEO_HTML)

    scene = xvideos.stash_action('sceneByURL', {'url': VIDEO_URL})

    assert scene['title'] == (
        'Ass Traffic Gaping asshole for this anal loving nympho')
    assert scene['performers'][0]['name'] == 'Nomi Melone'


def test_stash_scene_by_name(monkeypatch):
    monkeypatch.setattr(
        xvideos, 'http_text', lambda *args, **kwargs: SEARCH_HTML)

    scenes = xvideos.stash_action('sceneByName', {'name': 'nomi melone'})

    assert len(scenes) == 3
    assert scenes[0]['url'].startswith('https://www.xvideos.com/video.')


def test_stash_scene_by_fragment_filename_id(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return VIDEO_HTML

    monkeypatch.setattr(xvideos, 'http_text', fake_http)

    scene = xvideos.stash_action('sceneByFragment', {
        'files': [{
            'path': '/data/media/Ass Traffic Gaping asshole [ahltct2658].mp4',
        }],
    })

    assert calls == ['https://www.xvideos.com/video.ahltct2658/x']
    assert scene['url'] == CANONICAL_URL
    assert scene['date'] == '2015-02-18'


def test_stash_scene_by_fragment_title(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return SEARCH_HTML if '?k=' in url else VIDEO_HTML

    monkeypatch.setattr(xvideos, 'http_text', fake_http)

    scene = xvideos.stash_action('sceneByFragment', {
        'title': 'Nomi Melone gets anal sex Perfect Gonzo style by Ass Traffic',
    })

    assert any('?k=' in url for url in calls)
    assert calls[-1].startswith('https://www.xvideos.com/video.')
    assert scene['title'] == (
        'Ass Traffic Gaping asshole for this anal loving nympho')


def test_stash_scene_by_query_fragment(monkeypatch):
    monkeypatch.setattr(
        xvideos, 'http_text', lambda *args, **kwargs: VIDEO_HTML)

    scene = xvideos.stash_action(
        'sceneByQueryFragment', {'url': VIDEO_URL})

    assert scene['url'] == CANONICAL_URL


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(
        xvideos, 'http_text', lambda *args, **kwargs: PERFORMER_HTML)

    performer = xvideos.stash_action(
        'performerByURL', {'url': PERFORMER_URL})

    assert performer['name'] == 'Nomi Melone'
    assert performer['country'] == 'HU'


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(
        xvideos, 'http_text', lambda *args, **kwargs: SEARCH_HTML)

    performers = xvideos.stash_action(
        'performerByName', {'name': 'nomi melone'})

    assert performers[0]['name'] == 'Nomi Melone'
    assert performers[0]['url'] == PERFORMER_URL


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if '?k=' in url else PERFORMER_HTML

    monkeypatch.setattr(xvideos, 'http_text', fake_http)

    performer = xvideos.stash_action(
        'performerByFragment', {'name': 'Nomi Melone'})

    assert performer['name'] == 'Nomi Melone'


def test_stash_performer_by_fragment_url(monkeypatch):
    monkeypatch.setattr(
        xvideos, 'http_text', lambda *args, **kwargs: PERFORMER_HTML)

    performer = xvideos.stash_action(
        'performerByFragment', {'url': PERFORMER_URL})

    assert performer['name'] == 'Nomi Melone'


def test_yaml_declares_all_actions():
    text = (Path(__file__).parents[1] / 'xvideos.yml').read_text(
        encoding='utf-8')
    for action in (
            'sceneByURL', 'sceneByName', 'sceneByQueryFragment',
            'sceneByFragment', 'performerByURL', 'performerByName',
            'performerByFragment'):
        assert action in text


def test_stash_output_is_json_serialisable():
    scene = xvideos.parse_scene(VIDEO_HTML, VIDEO_URL)
    assert json.loads(json.dumps(scene)) == scene

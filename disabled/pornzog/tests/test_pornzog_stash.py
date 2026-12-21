import importlib.util
import json
from pathlib import Path

import pytest

SCRAPER = Path(__file__).parents[1] / 'pornzog_scraper.py'
SPEC = importlib.util.spec_from_file_location('pornzog_scraper', SCRAPER)
pornzog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pornzog)

FIXTURES = Path(__file__).parent / 'fixtures'
VIDEO_HTML = (FIXTURES / 'video.html').read_text(encoding='utf-8')
SEARCH_HTML = (FIXTURES / 'search.html').read_text(encoding='utf-8')
PERFORMER_HTML = (FIXTURES / 'performer.html').read_text(encoding='utf-8')
PORNSTARS_HTML = (FIXTURES / 'pornstars.html').read_text(encoding='utf-8')

VIDEO_URL = 'https://pornzog.com/video/27793390/threesome-sensual-tickle-challenge/'
PERFORMER_URL = 'https://pornzog.com/pornstar/dani-daniels/'


def test_parse_scene():
    scene = pornzog.parse_scene(VIDEO_HTML, VIDEO_URL)

    assert scene['title'] == 'Threesome Sensual Tickle Challenge'
    assert scene['url'] == VIDEO_URL
    assert scene['date'] == '2026-06-03'
    assert scene['image'] == (
        'https://tn1.pornzog.com/media/videos/tmb/027/793/390/1.jpg')
    assert scene['duration'] == 120
    assert scene['details'] == 'A scene description & more.'
    assert scene['studio'] == {
        'name': 'PornL',
        'url': 'https://pornzog.com/search/?site=pornl',
    }
    assert scene['performers'] == [
        {'name': 'Laura Erotic'}, {'name': 'Bamby Doll'}]
    assert scene['tags'] == [
        {'name': 'challenge'}, {'name': 'lesbian'},
        {'name': 'masturbation'}, {'name': 'sensual'},
        {'name': 'tattoo'}, {'name': 'threesome'}, {'name': 'tickle'},
    ]


def test_parse_scene_list():
    scenes = pornzog.parse_scene_list(SEARCH_HTML)

    assert len(scenes) == 2
    first = scenes[0]
    assert first['title'] == 'Threesome Sensual Tickle Challenge'
    assert first['url'] == VIDEO_URL
    assert first['date'] == '2026-06-03'
    assert first['image'] == (
        'https://tn1.pornzog.com/media/videos/tmb/027/793/390/1.jpg')
    assert first['duration'] == 120
    assert first['studio'] == {'name': 'PornL'}
    assert [tag['name'] for tag in first['tags']] == [
        'lesbian', 'masturbation', 'tattoo', 'threesome',
        'sensual', 'tickle', 'challenge',
    ]
    assert scenes[1]['studio'] == {'name': 'TXXX'}


@pytest.mark.parametrize('value,expected', [
    ('Threesome Sensual Tickle Challenge - PornZog.com - XXX Videos',
     'Threesome Sensual Tickle Challenge'),
    ('Scene [PornZog]', 'Scene'),
    ('Scene - Free Porn Clips.mp4', 'Scene'),
    ('Scene.Name.XXX.1080p.mp4', 'Scene Name XXX'),
])
def test_clean_title(value, expected):
    assert pornzog.clean_title(value) == expected


def test_search_matching_falls_back_to_shorter_query(monkeypatch):
    long_title = "Living my BI sexual Fantasy with Wolf Hudson and Naomi Nash"
    expected = "Living my BI sexual Fantasy with Wolf Hudson and Naomi Nash"
    calls = []

    def fake_search(query, limit=20):
        calls.append(query)
        if "wolf hudson" not in query.casefold():
            return [{"title": expected, "url": "https://pornzog.com/video/1/"}]
        return []

    monkeypatch.setattr(pornzog, "search_scenes", fake_search)
    results = pornzog.search_matching(long_title)
    assert results and results[0]["title"] == expected
    assert any("with" not in call.casefold() for call in calls)


def test_title_matching_rejects_unrelated_hits():
    assert not pornzog.title_matches("Rough Love Spunk Mouth", "Living my BI")
    assert pornzog.title_matches(
        "Living my BI sexual Fantasy with Wolf Hudson and Naomi Nash",
        "Living my BI sexual Fantasy")


def test_pick_best_scene():
    scenes = pornzog.parse_scene_list(SEARCH_HTML)

    exact = pornzog.pick_best_scene(scenes, 'threesome sensual tickle challenge')
    assert exact is scenes[0]

    prefix = pornzog.pick_best_scene(
        scenes, 'threesome sensual tickle challenge extended cut')
    assert prefix is scenes[0]

    assert pornzog.pick_best_scene([], 'anything') is None


def test_parse_performer():
    performer = pornzog.parse_performer(PERFORMER_HTML, PERFORMER_URL)

    assert performer['name'] == 'Dani Daniels'
    assert performer['url'] == PERFORMER_URL
    assert performer['image'] == (
        'https://tn1.pornzog.com/media/pornstars/14917.jpg')
    assert performer['aliases'] == 'Dani D, Dani Daniels, Kira Lee'
    assert performer['birthdate'] == '1989-09-23'
    assert performer['country'] == 'US'
    assert performer['ethnicity'] == 'Caucasian'
    assert performer['hair_color'] == 'Brunette'
    assert performer['eye_color'] == 'Blue'
    assert performer['height'] == '170'
    assert performer['weight'] == '55'
    assert performer['measurements'] == '86C-64-97'
    assert performer['tattoos'] == (
        'Small heart on lower stomach; script on right shoulder blade')
    assert 'piercings' not in performer
    assert performer['details'].startswith('Dani Daniels (born September 23, 1989)')


def test_performer_index(monkeypatch):
    monkeypatch.setattr(pornzog, 'http_text', lambda *args, **kwargs: PORNSTARS_HTML)

    entries = pornzog.performer_index()

    assert len(entries) == 6
    assert {'name': 'Lana Rhoades',
            'url': 'https://pornzog.com/pornstar/anna-kiriyama/'} in entries
    assert {'name': 'Dani Jensen',
            'url': 'https://pornzog.com/pornstar/anna-kishi/'} in entries


def test_search_performers(monkeypatch):
    monkeypatch.setattr(pornzog, 'http_text', lambda *args, **kwargs: PORNSTARS_HTML)

    results = pornzog.search_performers('dani')

    assert results[0]['name'] == 'Dani Daniels'
    names = [item['name'] for item in results]
    assert 'Dani Jensen' in names
    assert 'Bree Daniels' in names


def test_stash_scene_by_url(monkeypatch):
    monkeypatch.setattr(pornzog, 'http_text', lambda *args, **kwargs: VIDEO_HTML)

    scene = pornzog.stash_action('sceneByURL', {'url': VIDEO_URL})

    assert scene['title'] == 'Threesome Sensual Tickle Challenge'
    assert scene['performers'][0]['name'] == 'Laura Erotic'


def test_stash_scene_by_name_hydrates_description(monkeypatch):
    calls = []

    def fake_http(url, *args, **kwargs):
        calls.append(url)
        return SEARCH_HTML if '/search/' in url else VIDEO_HTML

    monkeypatch.setattr(pornzog, 'http_text', fake_http)

    scenes = pornzog.stash_action('sceneByName', {
        'name': 'Threesome Sensual Tickle Challenge',
    })

    assert len(scenes) == 2
    assert scenes[0]['details'] == 'A scene description & more.'
    assert scenes[0]['performers'] == [
        {'name': 'Laura Erotic'}, {'name': 'Bamby Doll'}]
    assert any('/search/' in url for url in calls)
    assert sum('/video/' in url for url in calls) == 2


def test_stash_scene_by_fragment(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return SEARCH_HTML if '/search/' in url else VIDEO_HTML

    monkeypatch.setattr(pornzog, 'http_text', fake_http)

    scene = pornzog.stash_action('sceneByFragment', {
        'files': [{
            'path': '/data/media/'
                    'Threesome Sensual Tickle Challenge - PornZog.com - XXX Videos.mp4',
        }],
    })

    assert scene['title'] == 'Threesome Sensual Tickle Challenge'
    assert scene['url'] == VIDEO_URL
    assert scene['performers'] == [
        {'name': 'Laura Erotic'}, {'name': 'Bamby Doll'}]


def test_stash_scene_by_fragment_no_match(monkeypatch):
    monkeypatch.setattr(
        pornzog, 'http_text', lambda *args, **kwargs: '<html></html>')

    assert pornzog.stash_action('sceneByFragment', {'title': 'nothing'}) == {}


def test_stash_performer_by_url(monkeypatch):
    monkeypatch.setattr(pornzog, 'http_text', lambda *args, **kwargs: PERFORMER_HTML)

    performer = pornzog.stash_action('performerByURL', {'url': PERFORMER_URL})

    assert performer['name'] == 'Dani Daniels'
    assert performer['birthdate'] == '1989-09-23'


def test_stash_performer_by_fragment_name(monkeypatch):
    def fake_http(url, *args, **kwargs):
        return PORNSTARS_HTML if '/pornstars/' in url else PERFORMER_HTML

    monkeypatch.setattr(pornzog, 'http_text', fake_http)

    performer = pornzog.stash_action(
        'performerByFragment', {'name': 'Dani Daniels'})

    assert performer['name'] == 'Dani Daniels'


def test_stash_performer_by_name(monkeypatch):
    monkeypatch.setattr(pornzog, 'http_text', lambda *args, **kwargs: PORNSTARS_HTML)

    performers = pornzog.stash_action('performerByName', {'name': 'dani'})

    assert performers[0] == {
        'name': 'Dani Daniels',
        'url': 'https://pornzog.com/pornstar/dani-daniels/',
    }


def test_thumbnail_url_groups_video_id():
    assert pornzog.thumbnail_url(27793390) == (
        'https://tn1.pornzog.com/media/videos/tmb/027/793/390/1.jpg')


def test_parse_scene_falls_back_to_derived_thumbnail():
    markup = (
        '<html><head>'
        '<meta property="og:title" content="A Scene">'
        '<meta property="og:url" content="'
        'https://pornzog.com/video/27793390/a-scene/">'
        '</head><body></body></html>')

    scene = pornzog.parse_scene(markup, VIDEO_URL)

    assert scene['image'] == (
        'https://tn1.pornzog.com/media/videos/tmb/027/793/390/1.jpg')
    assert 'details' not in scene


def test_parse_scene_list_falls_back_when_thumbnail_is_lazy_placeholder():
    placeholder = (
        'src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"')
    markup = SEARCH_HTML.replace(
        'data-original="https://tn1.pornzog.com/media/videos/tmb/027/793/390/1.jpg"',
        placeholder)

    scenes = pornzog.parse_scene_list(markup)

    assert scenes[0]['image'] == (
        'https://tn1.pornzog.com/media/videos/tmb/027/793/390/1.jpg')


def test_http_text_retries_direct_when_proxy_connection_fails(monkeypatch):
    calls = []

    def fake_fetch(url, proxy):
        calls.append(proxy)
        if proxy:
            raise pornzog.TransportError('CONNECT tunnel failed, response 503')
        return '<html>direct</html>'

    monkeypatch.setattr(pornzog, '_fetch', fake_fetch)
    monkeypatch.setattr(pornzog, '_proxy', lambda: 'http://proxy:3128')

    assert pornzog.http_text(VIDEO_URL) == '<html>direct</html>'
    assert calls == ['http://proxy:3128', None]


def test_http_text_keeps_explicit_proxy_failure(monkeypatch):
    def fake_fetch(url, proxy):
        raise pornzog.TransportError('CONNECT tunnel failed')

    monkeypatch.setattr(pornzog, '_fetch', fake_fetch)
    monkeypatch.setattr(pornzog, '_proxy', lambda: None)

    with pytest.raises(pornzog.TransportError):
        pornzog.http_text(VIDEO_URL, proxy='http://proxy:3128')


def test_video_id_and_url_helpers():
    assert pornzog.video_id_from(VIDEO_URL) == 27793390
    assert pornzog.video_id_from('27793390') == 27793390
    assert pornzog.video_id_from(
        'https://pornzog.com/embed.php?id=27793390') == 27793390
    assert pornzog.video_url_from('27793390') == 'https://pornzog.com/video/27793390/'


def test_invalid_video_raises():
    with pytest.raises(pornzog.ScraperError):
        pornzog.video_url_from('https://example.com/video/1/')

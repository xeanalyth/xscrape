import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import kvs_scraper as kvs  # noqa: E402


PORNICOM = """
<div class="item video-thumb  big-thumb desktop-thumb">
  <a href="https://www.pornicom.com/videos/1/test-title/">x</a>
  <img class="thumb" src="https://cdn.example/pornicom.jpg" alt="Pornicom title">
  <span class="time">12:34</span>
  <span class="title" itemprop="name"><a href="https://www.pornicom.com/videos/1/test-title/">Pornicom title</a></span>
  <meta itemprop="datePublished" content="2026-01-02">
</div>
"""

VIKIPORN = """
<div class="thumb" itemscope itemtype="https://schema.org/VideoObject">
  <a href="https://www.vikiporn.com/videos/2/test-title/">x</a>
  <img src="https://cdn.example/vikiporn.jpg" alt="Vikiporn title">
  <meta itemprop="name" content="Vikiporn title">
  <meta itemprop="duration" content="PT20M30S">
  <span class="length">20:30</span>
  <meta itemprop="uploadDate" content="2026-02-03T10:00:00+02:00">
</div>
"""

THREEMOVS = """
<div class="item thumb">
  <a href="https://www.3movs.com/videos/3/test-title/" title="3Movs title">
    <img data-src="https://cdn.example/3movs.jpg" alt="3Movs title">
    <div class="time">1:47</div>
  </a>
  <a class="title" href="https://www.3movs.com/videos/3/test-title/">3Movs title</a>
</div>
"""

AVEXXX = """
<div class="thumb thumb_rel item">
  <a href="https://avexxx.com/video/4/test-title/" title="Avexxx title">
    <div class="img-holder">
      <img data-original="https://cdn.example/avexxx.jpg" alt="Avexxx title">
      <div class="time">2:50</div>
    </div>
  </a>
</div>
"""


BABESTUBE = """
<div class="item thumb">
  <a href="https://www.babestube.com/videos/290372/test-title/" title="BabesTube title">
    <div class="img wrap_image">
      <img data-src="https://cdn.example/babestube.jpg" alt="BabesTube title">
      <div class="time">16:19</div>
    </div>
  </a>
  <div class="title">BabesTube title</div>
</div>
"""


SLEAZYNEASY = """
<div class="thumbs-list">
  <div class="thumb" itemscope itemtype="https://schema.org/VideoObject">
    <div class="thumb-inner">
      <a href="https://www.sleazyneasy.com/videos/3289412/love-triangle/" itemprop="url">
        <span class="img">
          <img class="lazy" src="https://cdn.example/placeholder.gif" data-original="https://cdn.example/sleazy.jpg" alt="Love triangle">
          <span class="length"><i>39:48</i></span>
        </span>
      </a>
      <div class="thumb-info">
        <div class="info-inner">
          <span class="title"><a href="https://www.sleazyneasy.com/videos/3289412/love-triangle/">Love triangle</a></span>
        </div>
      </div>
    </div>
  </div>
  <div class="thumb" itemscope itemtype="https://schema.org/VideoObject">
    <div class="thumb-inner">
      <a href="https://www.sleazyneasy.com/videos/3289413/playtime/" itemprop="url">
        <span class="img" data-poster="https://cdn.example/poster.jpg">
          <span class="length"><i>1:47</i></span>
        </span>
      </a>
      <div class="thumb-info">
        <div class="info-inner">
          <span class="title"><a href="https://www.sleazyneasy.com/videos/3289413/playtime/">Playtime</a></span>
        </div>
      </div>
    </div>
  </div>
</div>
"""


PORNGEM = """
<div class="grid grid-with-sb" id="list_videos_videos_list_search_result_items">
  <div class="grid-item item ">
    <a href="https://www.porngem.com/videos/mia-khalifa-turpia-325375/" title="Mia Khalifa - Turpia">
      <span class="thumb-out video-preview">
        <img class="thumb lazy-load" src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" data-original="https://cdn.example/porngem.jpg" alt="Mia Khalifa - Turpia" width="254" height="190"/>
        <span class="duration-block"><span class="duration-value">6:57</span></span>
      </span>
      <span class="video-title"> Mia Khalifa - Turpia </span>
    </a>
  </div>
</div>
<div class="pagination"></div>
"""


def test_parse_sleazyneasy_search_results():
    scenes = kvs.parse_scene_list(SLEAZYNEASY, "sleazyneasy")
    assert scenes == [
        {
            "title": "Love triangle",
            "url": "https://www.sleazyneasy.com/videos/3289412/love-triangle/",
            "image": "https://cdn.example/sleazy.jpg",
            "duration": 2388,
        },
        {
            "title": "Playtime",
            "url": "https://www.sleazyneasy.com/videos/3289413/playtime/",
            "image": "https://cdn.example/poster.jpg",
            "duration": 107,
        },
    ]


def test_sleazyneasy_search_uses_unblocked_listing(monkeypatch):
    requested = []

    def fake_http_text(url, proxy=None):
        requested.append(url)
        return SLEAZYNEASY

    monkeypatch.setattr(kvs, "http_text", fake_http_text)

    scenes = kvs.search_scenes("sleazyneasy", "Love triangle")

    assert requested == [
        "https://www.sleazyneasy.com/latest-updates/?q=Love%20triangle"]
    assert scenes[0]["url"].endswith("/3289412/love-triangle/")


def test_parse_porngem_search_results():
    scenes = kvs.parse_scene_list(PORNGEM, "porngem")
    assert scenes == [{
        "title": "Mia Khalifa - Turpia",
        "url": "https://www.porngem.com/videos/mia-khalifa-turpia-325375/",
        "image": "https://cdn.example/porngem.jpg",
        "duration": 417,
    }]


def test_parse_babestube_search_results():
    scenes = kvs.parse_scene_list(BABESTUBE, "babestube")
    assert scenes == [{
        "title": "BabesTube title",
        "url": "https://www.babestube.com/videos/290372/test-title/",
        "image": "https://cdn.example/babestube.jpg",
        "duration": 979,
    }]


def test_parse_pornicom_search_results():
    scenes = kvs.parse_scene_list(PORNICOM, "pornicom")
    assert scenes == [{
        "title": "Pornicom title",
        "url": "https://www.pornicom.com/videos/1/test-title/",
        "image": "https://cdn.example/pornicom.jpg",
        "duration": 754,
        "date": "2026-01-02",
    }]


def test_parse_vikiporn_search_results():
    scenes = kvs.parse_scene_list(VIKIPORN, "vikiporn")
    assert scenes == [{
        "title": "Vikiporn title",
        "url": "https://www.vikiporn.com/videos/2/test-title/",
        "image": "https://cdn.example/vikiporn.jpg",
        "duration": 1230,
        "date": "2026-02-03",
    }]


def test_parse_3movs_search_results():
    scenes = kvs.parse_scene_list(THREEMOVS, "3movs")
    assert scenes == [{
        "title": "3Movs title",
        "url": "https://www.3movs.com/videos/3/test-title/",
        "image": "https://cdn.example/3movs.jpg",
        "duration": 107,
    }]


def test_parse_avexxx_search_results():
    scenes = kvs.parse_scene_list(AVEXXX, "avexxx")
    assert scenes == [{
        "title": "Avexxx title",
        "url": "https://avexxx.com/video/4/test-title/",
        "image": "https://cdn.example/avexxx.jpg",
        "duration": 170,
    }]

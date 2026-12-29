#!/usr/bin/env python3
"""Shared runtime for the xscrape KVS site packages.

Every site in the family runs Kernel Video Sharing (KVS).  Video pages expose a
JavaScript ``flashvars`` object and a server-rendered metadata block; model
pages are ordinary HTML.  The site YAMLs, manifests and thin entry points live
in sibling packages; this module owns the parsers, HTTP/proxy handling, site
tables and Stash fragment wiring.

Two ways to use the script:

* Standalone CLI (``scene``, ``search``, ``performer``, ``performers``,
  ``batch``).
* Stash script scraper mode (``--stash <action>``) which reads a JSON fragment
  from stdin and writes a JSON fragment (or array of fragments) to stdout.

No third-party Python packages are required.  Proxy support follows the
environment Stash runs in: ``KVS_PROXY`` (or ``--proxy``) overrides, then the
standard ``HTTPS_PROXY``/``HTTP_PROXY``/``ALL_PROXY`` variables (upper or lower
case).  SOCKS proxies are supported through ``curl``.
"""

from __future__ import annotations

import argparse
import datetime as _dt
import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Iterable, List, Optional

# Local packages sit beside the shared helper tree; import it explicitly.
_XSCRAPE_SHARED = os.path.join(
    os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "_xscrape_shared")
if _XSCRAPE_SHARED not in sys.path:
    sys.path.insert(0, _XSCRAPE_SHARED)
from xscrape_common.tags import normalise_tag_list as _normalise_tag_list
from xscrape_common.index import run_index_cli
from xscrape_common.images import get_image_data_url
from xscrape_common.titles import pick_best as _pick_best_title
from xscrape_common.flaresolverr import request_with_session
from xscrape_common.flaresolverr import note_response as _note_response
from xscrape_common.flaresolverr import solver_default_url as _solver_default_url
from xscrape_common.flaresolverr import (
    clearance_headers as _clearance_headers,
    persist_solution as _persist_solution,
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PROXY_ENV_VARS = (
    "KVS_PROXY",
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
)
TIMEOUT = 30
SEARCH_QUERY_MAX_CHARS = 80
IMPERSONATE = os.environ.get("KVS_IMPERSONATE", "chrome") or "chrome"

# Some KVS sites answer every request with a Cloudflare challenge, including
# the media files.  For those sites a solved challenge is the only way in;
# direct requests never succeed, so the solver is the primary transport and a
# cached clearance is replayed when it is still warm.
FLARESOLVERR_URL = (
    os.environ.get("KVS_FLARESOLVERR_URL")
    or os.environ.get("FLARESOLVERR_URL")
    or _solver_default_url()
)
# Keep a cold solve inside the orchestrator's per-scraper budget.  The solver
# API call itself must stay well below the Stash scraper timeout.
FLARESOLVERR_TIMEOUT = int(
    os.environ.get("KVS_FLARESOLVERR_TIMEOUT_MS") or 45000)
FLARESOLVERR_SESSION = (
    os.environ.get("KVS_FLARESOLVERR_SESSION") or "kvs")
CHALLENGE_STATUSES = (403, 429, 503)

EXTENSION_RE = re.compile(
    r"(?i)\.(mp4|mkv|avi|mov|wmv|m4v|webm|ts|flv|mpe?g)$")
TITLE_NOISE_RE = re.compile(r"[\W_]+", re.UNICODE)
EDGE_SEPARATORS_RE = re.compile(r"^[\s\-\u2013\u2014_|:]+|[\s\-\u2013\u2014_|:]+$")

SITES: Dict[str, Dict[str, Any]] = {
    "porntrex": {
        "name": "Porntrex",
        "base": "https://www.porntrex.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?porntrex\.com/(?:video|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?porntrex\.com/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://www.porntrex.com/search/{query}/",
        "performer_index": "https://www.porntrex.com/models/",
    },
    "xozilla": {
        "name": "Xozilla",
        "base": "https://www.xozilla.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?xozilla\.com/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?xozilla\.com/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://www.xozilla.com/search/{query}/",
        "performer_index": "https://www.xozilla.com/models/",
    },
    "sexvid": {
        "name": "SexVid",
        "base": "https://www.sexvid.xxx",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?sexvid\.xxx/(?P<id>[^/?#]+\.html)(?:[?#].*)?$",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?sexvid\.xxx/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.sexvid.xxx/s/{query}/",
        "performer_index": "https://www.sexvid.xxx/pornstars/",
    },
    "babestube": {
        "name": "BabesTube",
        "base": "https://www.babestube.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?babestube\.com/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?babestube\.com/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://www.babestube.com/search/?q={query}",
        "performer_index": "https://www.babestube.com/models/",
    },
    "pornicom": {
        "name": "Pornicom",
        "base": "https://www.pornicom.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?pornicom\.com/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?pornicom\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.pornicom.com/search/?q={query}",
        "performer_index": "https://www.pornicom.com/pornstars/",
    },
    "3movs": {
        "name": "3Movs",
        "base": "https://www.3movs.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?3movs\.com/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?3movs\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.3movs.com/search_videos/?q={query}",
        "performer_index": "https://www.3movs.com/pornstars/",
    },
    "vikiporn": {
        "name": "Vikiporn",
        "base": "https://www.vikiporn.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?vikiporn\.com/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?vikiporn\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.vikiporn.com/search/?q={query}",
        "performer_index": "https://www.vikiporn.com/pornstars/",
    },
    "sleazyneasy": {
        "name": "Sleazyneasy",
        "base": "https://www.sleazyneasy.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?sleazyneasy\.com/videos/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?sleazyneasy\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        # /search/ is behind a Cloudflare challenge while the listing pages
        # are not.  The latest-updates listing accepts ?q= and returns the
        # same relevance-ranked result cards, so search goes through it.
        "search_url": "https://www.sleazyneasy.com/latest-updates/?q={query}",
        "performer_index": "https://www.sleazyneasy.com/pornstars/",
    },
    "ratxxx": {
        "name": "RAT.XXX",
        "base": "https://www.rat.xxx",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?rat\.xxx/videos/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?rat\.xxx/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://www.rat.xxx/search/{query}/",
        "performer_index": "https://www.rat.xxx/models/",
    },
    "pornid": {
        "name": "PornID",
        "base": "https://www.pornid.xxx",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?pornid\.(?:xxx|tv)/"
            r"(?P<id>[^/?#]+\.html)(?:[?#].*)?$",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?pornid\.(?:xxx|tv)/"
            r"pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.pornid.xxx/search/{query}/",
        "performer_index": "https://www.pornid.xxx/pornstars/",
    },
    "hdtube": {
        "name": "HDTube",
        "base": "https://www.hdtube.porn",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?hdtube\.porn/videos/(?P<id>[^/?#]+)/?",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?hdtube\.porn/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.hdtube.porn/search/{query}/",
        "performer_index": "https://www.hdtube.porn/pornstars/",
    },
    "trahkino": {
        "name": "TrahKino",
        "base": "https://trahkino.cc",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?trahkino\.(?:cc|net)/video/"
            r"(?:[A-Za-z0-9]+/)?(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?trahkino\.(?:cc|net)/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://trahkino.cc/search/{query}/",
        "performer_index": "https://trahkino.cc/models/",
    },
    "xxxi": {
        "name": "XXXi.PORN",
        "base": "https://xxxi.porn",
        "scene_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*xxxi\.porn/(?:video|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*xxxi\.porn/model/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/model/{slug}",
        "search_url": "https://xxxi.porn/search/{query}/",
        "performer_index": "https://xxxi.porn/porn-models",
    },
    "inxxx": {
        "name": "inXXX",
        "base": "https://www.inxxx.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?inxxx\.com/"
            r"(?:v/[^/?#]+\.xxx-video|embed/\d+)(?:[/?#]|$)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?inxxx\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.inxxx.com/s/{query}/",
        "performer_index": "https://www.inxxx.com/top-pornstars/",
    },
    "bdsmhole": {
        "name": "BDSMhole",
        "base": "https://www.bdsmhole.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?bdsmhole\.com/(?:video/[^/?#]+|embed/\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?bdsmhole\.com/pornstar/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstar/{slug}/",
        "search_url": "https://www.bdsmhole.com/search/?q={query}",
        "performer_index": "https://www.bdsmhole.com/pornstars/",
    },
    "porngem": {
        "name": "PornGem",
        "base": "https://www.porngem.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?porngem\.com/(?:videos/[^/?#]+-|embed/)"
            r"(?P<id>\d+)(?:[/?#]|$)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?porngem\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.porngem.com/search/{query}/",
        "performer_index": "https://www.porngem.com/pornstars/",
    },
    "analdin": {
        "name": "Analdin",
        "base": "https://www.analdin.xxx",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?analdin\.xxx/videos/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?analdin\.xxx/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://www.analdin.xxx/search/?q={query}",
        "performer_index": "https://www.analdin.xxx/models/",
    },
    "xgroovy": {
        "name": "XGroovy",
        "base": "https://xgroovy.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?xgroovy\.com/videos/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?xgroovy\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://xgroovy.com/search/?q={query}",
        "performer_index": "https://xgroovy.com/pornstars/",
    },
    "gayxnow": {
        "name": "GayXNow",
        "base": "https://www.gayxnow.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?gayxnow\.com/video/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?gayxnow\.com/pornstars/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstars/{slug}/",
        "search_url": "https://www.gayxnow.com/search/?q={query}",
        "performer_index": "https://www.gayxnow.com/pornstars/",
    },
    "gay0day": {
        "name": "Gay0Day",
        "base": "https://gay0day.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?gay0day\.com/videos/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?gay0day\.com/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://gay0day.com/search/?q={query}",
        "performer_index": "https://gay0day.com/models/",
    },
    "love4porn": {
        "name": "Love4Porn",
        "base": "https://love4porn.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?love4porn\.com/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?love4porn\.com/performers/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/performers/{slug}/",
        "search_url": "https://love4porn.com/search/{query}/",
        "performer_index": "https://love4porn.com/performers/",
        # Every page answers a Cloudflare challenge on this egress.
        "solver": True,
    },
    "crazyporn": {
        "name": "CrazyPorn",
        "base": "https://crazyporn.xxx",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?crazyporn\.xxx/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?crazyporn\.xxx/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://crazyporn.xxx/search/{query}/",
        "performer_index": "https://crazyporn.xxx/models/",
        # Every page answers a Cloudflare challenge on this egress.
        "solver": True,
    },
    "pornbimbo": {
        "name": "PornBimbo",
        "base": "https://pornbimbo.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?pornbimbo\.com/(?:video|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?pornbimbo\.com/models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        # The /search/<query>/ path answers 403 to direct requests; the form's
        # query-string variant is the one that works.
        "search_url": "https://pornbimbo.com/search/?q={query}",
        "performer_index": "https://pornbimbo.com/models/",
    },
    "pornoreino": {
        "name": "PornoReino",
        "base": "https://en.pornoreino.com",
        "scene_url": re.compile(
            r"^https?://(?:(?:en|www|pt)\.)?pornoreino\.com/"
            r"(?:videos|embed)/(?P<id>[^/?#]+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:(?:en|www|pt)\.)?pornoreino\.com/"
            r"pornstar/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/pornstar/{slug}",
        "search_url": "https://en.pornoreino.com/search-porn/{query}",
        "performer_index": "https://en.pornoreino.com/pornstars",
    },
    "teenporn24": {
        "name": "TeenPorn24",
        "base": "https://teenporn24.net",
        "scene_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*teenporn24\.net/"
            r"(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*teenporn24\.net/"
            r"models/(?P<slug>[^/?#]+)/?",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://teenporn24.net/search/?q={query}",
        "performer_index": "https://teenporn24.net/models/",
    },
    "xcafe": {
        "name": "xCafe",
        "base": "https://xcafe.com",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?xcafe\.com/(?:embed/)?(?P<id>\d+)/?"
            r"(?:[?#].*)?$",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?xcafe\.com/models/(?P<slug>[^/?#]+)/?$",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://xcafe.com/videos/?q={query}",
        "performer_index": "https://xcafe.com/models/",
    },
    "okxxx": {
        "name": "OK.XXX",
        "base": "https://ok.xxx",
        "scene_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*ok\.xxx/(?:video|embed)/"
            r"(?P<id>\d+)(?:/[^?#]*)?(?:[?#].*)?$",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*ok\.xxx/models/"
            r"(?!(?:videos|updated|favorites|abc)(?:/|$))"
            r"(?P<slug>[^/?#]+)/?(?:[?#].*)?$",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://ok.xxx/search/?q={query}",
        "performer_index": "https://ok.xxx/models/",
    },
    "4kporn": {
        "name": "4kPorn.XXX",
        "base": "https://4kporn.xxx",
        "scene_url": re.compile(
            r"^https?://(?:www\.)?4kporn\.xxx/(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:www\.)?4kporn\.xxx/models/"
            r"(?!\d+/?(?:[?#].*)?$)(?P<slug>[^/?#]+)/?(?:[?#].*)?$",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://4kporn.xxx/search/{query}/",
        "performer_index": "https://4kporn.xxx/models/",
        # Every page answers a Cloudflare challenge without a browser TLS
        # fingerprint on this egress; impersonate first, with the solver as
        # fallback.
        "impersonate": True,
        "solver_timeout_ms": 60000,
    },
    "pornkut": {
        "name": "PORNKUT",
        "base": "https://www.pornkut.com",
        "scene_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*pornkut\.com/"
            r"(?:videos|embed)/(?P<id>\d+)",
            re.I,
        ),
        "model_url": re.compile(
            r"^https?://(?:[a-z0-9-]+\.)*pornkut\.com/models/"
            r"(?!\d+/?(?:[?#].*)?$)(?P<slug>[^/?#]+)/?(?:[?#].*)?$",
            re.I,
        ),
        "model_path": "/models/{slug}/",
        "search_url": "https://www.pornkut.com/search/?q={query}",
        "performer_index": "https://www.pornkut.com/models/",
    },
}

FLASHVARS_SITES = {
    "babestube", "pornicom", "3movs", "vikiporn",
    "sleazyneasy", "porngem", "bdsmhole", "analdin", "gayxnow",
}

HOSTS = {
    "porntrex.com": "porntrex",
    "xozilla.com": "xozilla",
    "sexvid.xxx": "sexvid",
    "babestube.com": "babestube",
    "pornicom.com": "pornicom",
    "3movs.com": "3movs",
    "vikiporn.com": "vikiporn",
    "sleazyneasy.com": "sleazyneasy",
    "rat.xxx": "ratxxx",
    "pornid.xxx": "pornid",
    "pornid.tv": "pornid",
    "hdtube.porn": "hdtube",
    "trahkino.cc": "trahkino",
    "trahkino.net": "trahkino",
    "xxxi.porn": "xxxi",
    "inxxx.com": "inxxx",
    "bdsmhole.com": "bdsmhole",
    "porngem.com": "porngem",
    "analdin.xxx": "analdin",
    "xgroovy.com": "xgroovy",
    "gayxnow.com": "gayxnow",
    "gay0day.com": "gay0day",
    "love4porn.com": "love4porn",
    "crazyporn.xxx": "crazyporn",
    "pornbimbo.com": "pornbimbo",
    "pornoreino.com": "pornoreino",
    "teenporn24.net": "teenporn24",
    "xcafe.com": "xcafe",
    "ok.xxx": "okxxx",
    "4kporn.xxx": "4kporn",
    "pornkut.com": "pornkut",
}

GENERIC_DESCRIPTIONS = {
    "xozilla": frozenset({"xozilla hd free porn videos and sex movies"}),
    "4kporn": frozenset({
        "find the best and latest hd porn videos here, "
        "search by tag, category, model, date.",
    }),
}

COUNTRY_MAP = {
    "united states": "US",
    "united states of america": "US",
    "usa": "US",
    "united kingdom": "GB",
    "england": "GB",
    "scotland": "GB",
    "wales": "GB",
    "northern ireland": "GB",
    "canada": "CA",
    "australia": "AU",
    "new zealand": "NZ",
    "france": "FR",
    "germany": "DE",
    "italy": "IT",
    "spain": "ES",
    "brazil": "BR",
    "japan": "JP",
    "south korea": "KR",
    "china": "CN",
    "russia": "RU",
    "russian federation": "RU",
    "ukraine": "UA",
    "czech republic": "CZ",
    "czechia": "CZ",
    "hungary": "HU",
    "poland": "PL",
    "romania": "RO",
    "mexico": "MX",
    "colombia": "CO",
    "argentina": "AR",
    "venezuela": "VE",
    "netherlands": "NL",
    "belgium": "BE",
    "sweden": "SE",
    "norway": "NO",
    "denmark": "DK",
    "finland": "FI",
    "switzerland": "CH",
    "austria": "AT",
    "ireland": "IE",
    "portugal": "PT",
    "greece": "GR",
    "turkey": "TR",
    "india": "IN",
    "philippines": "PH",
    "thailand": "TH",
    "vietnam": "VN",
    "south africa": "ZA",
    "nigeria": "NG",
    "kenya": "KE",
    "lebanon": "LB",
    "israel": "IL",
    "egypt": "EG",
    "morocco": "MA",
    "iran": "IR",
    "iraq": "IQ",
    "syria": "SY",
    "jordan": "JO",
    "saudi arabia": "SA",
    "united arab emirates": "AE",
    "pakistan": "PK",
    "bangladesh": "BD",
    "sri lanka": "LK",
    "nepal": "NP",
    "indonesia": "ID",
    "malaysia": "MY",
    "singapore": "SG",
    "hong kong": "HK",
    "taiwan": "TW",
    "croatia": "HR",
    "serbia": "RS",
    "slovakia": "SK",
    "slovenia": "SI",
    "bulgaria": "BG",
    "estonia": "EE",
    "latvia": "LV",
    "lithuania": "LT",
    "belarus": "BY",
    "kazakhstan": "KZ",
    "chile": "CL",
    "peru": "PE",
    "ecuador": "EC",
    "uruguay": "UY",
    "paraguay": "PY",
    "cuba": "CU",
    "dominican republic": "DO",
    "puerto rico": "PR",
}

SOCKS_HINT = "curl is required for SOCKS proxies; install curl or unset the proxy variables."


class ScraperError(RuntimeError):
    """Raised when a site cannot be read or returns unexpected data."""

    def __init__(self, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.status = status


class BlockedError(ScraperError):
    """The site is behind a challenge that this egress cannot clear."""


_proxy_override: Optional[str] = None


def _normalize_proxy(value):
    """Use remote DNS for SOCKS proxies (curl/socks5h) inside containers."""
    text = str(value or "").strip()
    if text.casefold().startswith("socks5://"):
        return "socks5h://" + text[len("socks5://"):]
    if text.casefold().startswith("socks4://"):
        return "socks4a://" + text[len("socks4://"):]
    return text


def _proxy() -> Optional[str]:
    if _proxy_override:
        return _normalize_proxy(_proxy_override)
    for name in PROXY_ENV_VARS:
        value = os.environ.get(name)
        if value and value.strip():
            return _normalize_proxy(value.strip())
    return None


def _request_headers(url: str, proxy: Optional[str]) -> Dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    }
    clearance = _clearance_headers(url, proxy)
    if clearance.get("User-Agent"):
        headers["User-Agent"] = clearance["User-Agent"]
    if clearance.get("Cookie"):
        headers["Cookie"] = clearance["Cookie"]
    return headers


def _curl_text(url: str, proxy: str) -> str:
    headers = _request_headers(url, proxy)
    cmd = [
        "curl",
        "-sSL",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        headers["User-Agent"],
        "-H",
        "Accept: " + headers["Accept"],
        "-H",
        "Accept-Language: " + headers["Accept-Language"],
    ]
    if headers.get("Cookie"):
        cmd.extend(["-H", "Cookie: " + headers["Cookie"]])
    cmd.extend([
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ])
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "KVS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.strip() or f"exit code {proc.returncode}"
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition("\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_text(url: str, proxy: Optional[str]) -> str:
    request = urllib.request.Request(
        url,
        headers=_request_headers(url, proxy),
    )
    # ProxyHandler({}) disables urllib's implicit environment proxy. The
    # caller has already resolved KVS_PROXY / HTTPS_PROXY / NO_PROXY, so None
    # here means a genuinely direct request.
    proxies = {"http": proxy, "https": proxy} if proxy else {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    open_request = opener.open

    try:
        with open_request(request, timeout=TIMEOUT) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(
            f"Request failed for {url}: {exc.reason}. "
            "Set KVS_PROXY, HTTPS_PROXY or HTTP_PROXY if the site is blocked "
            "in your region."
        ) from exc
    return body.decode(charset, "replace")


def _bypass_proxy(url: str) -> bool:
    host = urllib.parse.urlsplit(url).hostname
    if not host:
        return False
    try:
        return urllib.request.proxy_bypass(host)
    except (OSError, ValueError):
        return False


def _challenge_text(text: str) -> bool:
    """True when *text* is an anti-bot interstitial rather than content."""
    head = (text or "")[:40000]
    return bool(
        "data-pow=" in head
        or "Establishing a secure connection" in head
        or "shield-challenge.js" in head
        or re.search(
            r"(?is)<title>\s*(?:just a moment|attention required|access denied)",
            head,
        )
    )


def _site_config(url: str) -> Optional[Dict[str, Any]]:
    host = (urllib.parse.urlsplit(url).hostname or "").casefold()
    if host.startswith("www."):
        host = host[4:]
    site = HOSTS.get(host)
    return SITES.get(site) if site else None


def _site_wants_solver(url: str) -> bool:
    cfg = _site_config(url)
    return bool(cfg and cfg.get("solver"))


def _site_impersonates(url: str) -> bool:
    cfg = _site_config(url)
    return bool(cfg and cfg.get("impersonate"))


def _solver_active(url: str) -> bool:
    return _site_wants_solver(url) and bool(FLARESOLVERR_URL)


_solver_last_error = ""


def solver_text(url: str, proxy: Optional[str] = None) -> Optional[str]:
    """Fetch *url* through FlareSolverr, or return ``None`` when unavailable.

    FlareSolverr's browser ignores the proxy environment, so the resolved
    proxy is forwarded in the payload.  The solver API itself is always
    called directly: it is a local service and must never be routed through
    the external proxy.
    """
    global _solver_last_error  # noqa: PLW0603 - diagnostics for http_text
    _solver_last_error = ""
    if not FLARESOLVERR_URL:
        _solver_last_error = "solver is not configured"
        return None
    proxy = proxy if proxy is not None else _proxy()
    if proxy and _bypass_proxy(url):
        proxy = None
    timeout_ms = FLARESOLVERR_TIMEOUT
    cfg = _site_config(url)
    if cfg and cfg.get("solver_timeout_ms"):
        timeout_ms = int(cfg["solver_timeout_ms"])
    payload = {
        "cmd": "request.get",
        "url": url,
        "maxTimeout": timeout_ms,
    }
    data = request_with_session(
        FLARESOLVERR_URL, payload, timeout_ms / 1000 + 10,
        session=FLARESOLVERR_SESSION, proxy=proxy)
    if not isinstance(data, dict):
        _solver_last_error = "solver returned no response"
        return None
    status = str(data.get("status") or "").strip()
    if status.casefold() != "ok":
        message = str(
            data.get("message") or data.get("error") or "").strip()
        detail = "solver status {}".format(status or "unknown")
        if message:
            detail += ": " + message
        _solver_last_error = detail
        return None
    _persist_solution(url, data, proxy)
    solution = data.get("solution") or {}
    body = solution.get("response")
    if not body:
        _solver_last_error = "solver returned an empty response"
        return None
    return str(body)


def _blocked_message(url: str, route: Optional[str],
                     plain_error: str = "",
                     saw_challenge: bool = False) -> str:
    parts = []
    if plain_error:
        parts.append("request failed: " + plain_error)
    elif saw_challenge:
        parts.append("request returned a Cloudflare challenge")
    if _solver_last_error:
        parts.append(_solver_last_error)
    elif not FLARESOLVERR_URL:
        parts.append("solver is not configured")
    else:
        parts.append("solver returned no usable response")
    via = "via configured proxy" if route else "direct"
    return (
        "Request failed for {} ({}); Cloudflare did not clear ({})".format(
            url, via, "; ".join(parts)))


def http_text(url: str, proxy: Optional[str] = None) -> str:
    """GET *url* and return the decoded HTML, using the configured proxy.

    Cloudflare-gated sites (``"solver": True``) go through FlareSolverr
    directly; the direct request cannot clear the challenge.  Other sites
    keep the plain request and fall back to the solver only when the response
    is a challenge page.
    """
    global _solver_last_error  # noqa: PLW0603 - cleared before each solver call
    explicit = bool(proxy) or bool(_proxy_override)
    route = proxy or _proxy()
    if route and not explicit and _bypass_proxy(url):
        route = None

    if _solver_active(url):
        _solver_last_error = ""
        solved = solver_text(url, route)
        if solved is not None and not _challenge_text(solved):
            return solved
        # A warm clearance may let a plain request through even when a fresh
        # solve failed; try it before reporting a block.
        plain_error = ""
        body = None
        try:
            body = _plain_text(url, route)
        except ScraperError as exc:
            plain_error = str(exc)
        if body is not None and not _challenge_text(body):
            return body
        raise BlockedError(_blocked_message(
            url, route, plain_error=plain_error,
            saw_challenge=body is not None))

    # A configured proxy egress can itself be rejected by Cloudflare while the
    # target answers direct requests. Try the configured route first, then
    # repeat without it when the proxy fails or returns a challenge.
    attempts: List[Optional[str]] = [route, None] if route else [None]
    impersonate = _site_impersonates(url)
    plain_errors: List[str] = []
    saw_challenge = False
    for attempt_proxy in attempts:
        if impersonate:
            try:
                body = _curl_cffi_text(url, attempt_proxy)
            except ScraperError as exc:
                plain_errors.append(str(exc))
                body = None
            if body is not None and not _challenge_text(body):
                return body
            if body is not None:
                saw_challenge = True
        body = None
        try:
            body = _plain_text(url, attempt_proxy)
        except ScraperError as exc:
            plain_errors.append(str(exc))
            if attempt_proxy is not None:
                continue
            if exc.status not in CHALLENGE_STATUSES:
                raise
            continue
        if body is not None and not _challenge_text(body):
            return body
        if body is not None:
            saw_challenge = True
        # A challenge or proxy failure on one route falls through to the next.

    _solver_last_error = ""
    solved = solver_text(url, route)
    if solved is not None and not _challenge_text(solved):
        return solved
    raise BlockedError(_blocked_message(
        url, route, plain_error="; ".join(plain_errors),
        saw_challenge=saw_challenge))


def _curl_cffi_text(url: str, proxy: Optional[str]) -> str:
    """Fetch *url* with Chrome TLS impersonation when curl_cffi is present."""
    try:
        from curl_cffi import requests as curl_requests
    except ImportError as exc:
        raise ScraperError("curl_cffi is not installed") from exc

    kwargs: Dict[str, Any] = {
        "impersonate": IMPERSONATE,
        "timeout": TIMEOUT,
        "headers": _request_headers(url, proxy),
        "allow_redirects": True,
    }
    if proxy:
        kwargs["proxies"] = {"http": proxy, "https": proxy}
    try:
        response = curl_requests.get(url, **kwargs)
    except Exception as exc:  # curl_cffi has its own exception hierarchy
        raise ScraperError(f"Request failed for {url}: {exc}") from exc

    status = int(response.status_code)
    if status >= 400:
        _note_response(url, status, proxy)
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    _note_response(url, status, proxy)
    return response.text


def _plain_text(url: str, proxy: Optional[str]) -> str:
    try:
        if proxy:
            if shutil.which("curl"):
                body = _curl_text(url, proxy)
            elif proxy.lower().startswith("socks"):
                raise ScraperError(SOCKS_HINT)
            else:
                body = _urllib_text(url, proxy)
        else:
            body = _urllib_text(url, None)
    except ScraperError as exc:
        _note_response(url, exc.status, proxy)
        raise
    _note_response(url, 200, proxy)
    return body


def _curl_bytes(url: str, proxy: str) -> bytes:
    cmd = [
        "curl",
        "-sSL",
        "--max-time",
        str(TIMEOUT),
        "--proxy",
        proxy,
        "-A",
        USER_AGENT,
        "-w",
        "\n__HTTP_STATUS__%{http_code}",
        url,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True)
    except FileNotFoundError as exc:  # pragma: no cover - environment specific
        raise ScraperError(
            "curl is required when a proxy is configured; install curl or unset "
            "KVS_PROXY/HTTPS_PROXY/HTTP_PROXY/ALL_PROXY"
        ) from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip() or (
            f"exit code {proc.returncode}")
        raise ScraperError(f"Request failed for {url}: {detail}")

    body, _, status_text = proc.stdout.rpartition(b"\n__HTTP_STATUS__")
    try:
        status = int(status_text or 0)
    except ValueError:
        status = 0
    if status >= 400:
        raise ScraperError(f"HTTP {status} for {url}", status=status)
    return body


def _urllib_bytes(url: str, proxy: Optional[str]) -> bytes:
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "image/avif,image/webp,image/*,*/*;q=0.8",
    })
    proxies = {"http": proxy, "https": proxy} if proxy else {}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(proxies))
    open_request = opener.open
    try:
        with open_request(request, timeout=TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise ScraperError(f"HTTP {exc.code} for {url}", status=exc.code) from exc
    except urllib.error.URLError as exc:
        raise ScraperError(f"Request failed for {url}: {exc.reason}") from exc


def http_bytes(url: str, proxy: Optional[str] = None) -> bytes:
    """GET *url* and return the raw body, using the configured proxy."""
    explicit = bool(proxy) or bool(_proxy_override)
    proxy = proxy or _proxy()
    if proxy and not explicit and _bypass_proxy(url):
        proxy = None
    if proxy:
        if shutil.which("curl"):
            return _curl_bytes(url, proxy)
        if proxy.lower().startswith("socks"):
            raise ScraperError(SOCKS_HINT)
        return _urllib_bytes(url, proxy)
    return _urllib_bytes(url, None)


# Stash refetches scene images without the page's Referer, and the KVS
# ``mjedge.net`` screenshot CDN intermittently answers that with HTTP 403.
# Embed those images as data URIs at scrape time so Stash never refetches them.
EMBED_IMAGE_HOSTS = ("mjedge.net",)


def _embed_host(url: str) -> bool:
    host = (urllib.parse.urlsplit(url or "").hostname or "").lower()
    return any(host == suffix or host.endswith("." + suffix)
               for suffix in EMBED_IMAGE_HOSTS)


def embed_image(url: Optional[str]) -> Optional[str]:
    """Return a data URI for a flaky image host, or the URL unchanged.

    Non-target hosts are left as plain URLs. A failed fetch on a target host
    returns ``None`` so Stash does not retry the URL in its own HTTP context.
    """
    if not url or url.startswith("data:") or not _embed_host(url):
        return url
    return get_image_data_url(
        url,
        client=lambda target, headers=None, timeout=None: (
            http_bytes(target), ""),
        timeout=TIMEOUT,
    )


# ---------------------------------------------------------------------------
# URL / site helpers
# ---------------------------------------------------------------------------


def site_from_url(value: Any) -> str:
    text = str(value or "").strip()
    if text.startswith("//"):
        text = "https:" + text
    parsed = urllib.parse.urlsplit(text if "://" in text else f"https://{text}")
    host = (parsed.hostname or "").casefold()
    if host.startswith("www."):
        host = host[4:]
    for suffix, site in HOSTS.items():
        if host == suffix or host.endswith("." + suffix):
            return site
    raise ScraperError(f"Unsupported KVS site in {value!r}")


def _site_or_raise(site: Optional[str], url: Any) -> str:
    if site:
        if site not in SITES:
            raise ScraperError(f"Unsupported KVS site: {site!r}")
        return site
    return site_from_url(url)


def is_scene_url(site: str, url: Any) -> bool:
    return bool(SITES[site]["scene_url"].match(str(url or "").strip()))


def is_model_url(site: str, url: Any) -> bool:
    match = SITES[site]["model_url"].match(str(url or "").strip())
    if not match:
        return False
    return len(match.group("slug")) > 1


def _absolute_url(base: str, value: Any) -> Optional[str]:
    if value is None:
        return None
    text = html.unescape(str(value)).strip()
    if not text:
        return None
    if text.startswith("//"):
        scheme = urllib.parse.urlsplit(base).scheme or "https"
        text = f"{scheme}:{text}"
    return urllib.parse.urljoin(base, text)


def _slugify(value: Any) -> str:
    text = str(value or "").replace("&", " and ")
    text = re.sub(r"['\u2019]", "", text)
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-")


def performer_url_from(site: str, value: Any) -> str:
    """Accept a performer URL, a model slug or a name."""
    text = str(value or "").strip()
    if not text:
        raise ScraperError("Performer target is empty")

    cfg = SITES[site]
    if "://" in text or text.startswith("//"):
        absolute = _absolute_url(cfg["base"] + "/", text)
        try:
            target_site = site_from_url(absolute)
        except ScraperError as exc:
            raise ScraperError(f"Not a {cfg['name']} performer URL: {value!r}") from exc
        if target_site != site or not is_model_url(site, absolute):
            raise ScraperError(f"Not a {cfg['name']} performer URL: {value!r}")
        return absolute

    # A bare value is either an already-slugged directory name or a model
    # name.  Do not let spaces slip through as a URL slug.
    if re.fullmatch(r"[A-Za-z0-9._-]+", text.strip("/")):
        slug = text.strip("/")
        if len(slug) > 1:
            return f"{cfg['base']}{cfg['model_path'].format(slug=slug)}"

    slug = _slugify(text)
    if not slug:
        raise ScraperError(f"Could not find a {cfg['name']} performer in {value!r}")
    return f"{cfg['base']}{cfg['model_path'].format(slug=slug)}"


# ---------------------------------------------------------------------------
# Small parsing helpers
# ---------------------------------------------------------------------------


def _now() -> _dt.datetime:
    return _dt.datetime.now(_dt.timezone.utc)


def _clean_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = re.sub(r"(?is)<br\s*/?>", "\n", str(value))
    text = re.sub(r"(?is)</p\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip() or None


def _clean_details(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value)
    text = re.sub(r"(?is)<br\s*/?>", "\n", text)
    text = re.sub(r"(?is)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n\n".join(line for line in lines if line).strip() or None


def _match(text: str, pattern: str, flags: int = re.S | re.I) -> Optional[str]:
    match = re.search(pattern, text, flags)
    return match.group(1) if match else None


def _attr(tag: str, name: str) -> Optional[str]:
    match = re.search(
        rf'\b{re.escape(name)}\s*=\s*(["\'])(.*?)\1', tag, re.S | re.I)
    return html.unescape(match.group(2)).strip() if match else None


def _img_src(block: str) -> Optional[str]:
    for tag in re.findall(r"<img\b[^>]*>", block, re.I | re.S):
        for name in ("data-original", "data-src", "src"):
            value = _attr(tag, name)
            if value and not value.startswith("data:"):
                return value
    return None


def _anchors(block: str, href_part: str, base: str) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    seen = set()
    for match in re.finditer(
            r"<a\b([^>]*)>(.*?)</a>", block, re.S | re.I):
        href = None
        attrs = match.group(1)
        attr_match = re.search(r'\bhref\s*=\s*(["\'])(.*?)\1', attrs, re.I | re.S)
        if attr_match:
            href = html.unescape(attr_match.group(2)).strip()
        if not href or href_part not in href:
            continue
        name = _clean_text(match.group(2))
        if not name or name.casefold() in {"suggest", "+ | suggest"}:
            continue
        url = _absolute_url(base, href)
        if not url:
            continue
        key = url.casefold()
        if key in seen:
            continue
        seen.add(key)
        results.append({"name": name, "url": url})
    return results


def _og(html_text: str, prop: str) -> Optional[str]:
    wanted = prop.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        name = (_attr(tag, "property") or _attr(tag, "name") or "").casefold()
        if name == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _meta(html_text: str, name: str) -> Optional[str]:
    wanted = name.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        tag_name = (_attr(tag, "name") or _attr(tag, "property") or "").casefold()
        if tag_name == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _itemprop_meta(html_text: str, prop: str) -> Optional[str]:
    wanted = prop.casefold()
    for tag in re.findall(r"<meta\b[^>]*>", html_text, re.I | re.S):
        tag_prop = (_attr(tag, "itemprop") or "").casefold()
        if tag_prop == wanted:
            value = _attr(tag, "content")
            if value is not None:
                return value
    return None


def _canonical_url(html_text: str, fallback: str) -> str:
    for tag in re.findall(r"<link\b[^>]*>", html_text, re.I):
        if re.search(r"\brel\s*=\s*[\"']?canonical\b", tag, re.I):
            href = _attr(tag, "href")
            if href:
                return _absolute_url(fallback, href) or fallback
    og_url = _og(html_text, "og:url")
    if og_url:
        return _absolute_url(fallback, og_url) or fallback
    return fallback


def _xxxi_canonical_url(
        html_text: str, fallback: str, canonical: str) -> str:
    """Keep XXXi.PORN URLs on the site's own domain.

    The site aliases rusoska.com as its canonical host while OG metadata and
    the requested URL stay on xxxi.porn (or a language subdomain).  Prefer the
    first candidate on an xxxi.porn host so Stash stores and matches the URL
    the user actually has.
    """
    candidates = [canonical, _og(html_text, "og:url"), fallback]
    for candidate in candidates:
        if not candidate:
            continue
        absolute = _absolute_url(fallback, candidate)
        if not absolute:
            continue
        host = (urllib.parse.urlsplit(absolute).hostname or "").casefold()
        if host == "xxxi.porn" or host.endswith(".xxxi.porn"):
            return absolute
    return canonical


def _document_title(html_text: str) -> Optional[str]:
    return _clean_text(_match(html_text, r"(?is)<title\b[^>]*>(.*?)</title>"))


def _strip_site_suffix(title: Optional[str], site: str) -> Optional[str]:
    if not title:
        return None
    text = str(title)
    patterns = {
        "porntrex": r"\s*\|\s*Porntrex\.com.*$",
        "xozilla": r"\s*/\s*Xozilla\.com\s*$",
        "sexvid": r"\s*-\s*SexVid\.xxx\s*$",
        "babestube": r"\s*@\s*BabesTube\.com\s*$",
        "pornicom": r"\s*-\s*pornicom\.com.*$",
        "3movs": r"\s*-\s*(?:Porn Movies\s*-\s*)?3Movs.*$",
        "vikiporn": r"\s*-\s*vikiporn\.com.*$",
        "porngem": r"\s*\|\s*PornGem.*$",
        "bdsmhole": r"\s*\|\s*BDSMhole.*$",
        "analdin": r"\s*/\s*Analdin\.com\s*$",
        "xgroovy": r"\s*-\s*XGroovy.*$",
        "hdtube": r"\s+-\s+HD Porn Tube\s*$",
        "pornbimbo": r"\s*\|\s*PornBimbo.*$",
        "love4porn": r"\s*[-|]\s*Love\s*4\s*Porn.*$",
        "crazyporn": r"\s*[-|/]\s*CrazyPorn.*$",
        "xxxi": r"\s*-\s*XXXi\.PORN(?: Video)?\s*$",
        "inxxx": r"\s*-\s*inXXX\.com.*$",
        "pornoreino": r"\s*[»|]\s*PornoReino\.com\s*$",
        "teenporn24": r"\s*-\s*Teen Porn Videos\s*$",
        "xcafe": r"\s*-\s*xCafe(?:\.Com)?\s*$",
        "pornid": r"\s*-\s*PornID(?:\s+XXX)?\s*$",
        "okxxx": r"\s*-\s*OK\.XXX\s*$",
        "4kporn": r"\s*[-|]?\s*4kPorn\.XXX\s*$",
        "pornkut": r"\s*[-|]\s*PORNKUT(?:\.COM)?\s*$",
        "gay0day": r"(?:'s)?\s+Gay porn model\s*$",
    }
    pattern = patterns.get(site)
    if pattern:
        text = re.sub(pattern, "", text, flags=re.I)
    return _clean_text(text)


def _split_list(value: Any) -> List[str]:
    if isinstance(value, str):
        raw = re.split(r",", value)
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    elif isinstance(value, dict):
        raw = list(value.values())
    else:
        raw = []
    result: List[str] = []
    seen = set()
    for item in raw:
        if isinstance(item, dict):
            item = item.get("name") or item.get("title")
        name = _clean_text(item)
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append(name)
    return result


def _tags_from(groups: Iterable[Iterable[str]]) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    seen = set()
    for group in groups:
        for item in group:
            name = _clean_text(item)
            if not name or not re.search(r"[A-Za-z0-9]", name):
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            result.append({"name": name})
    return result


def _performers_from(groups: Iterable[Iterable[Dict[str, str]]]) -> List[Dict[str, str]]:
    result: List[Dict[str, str]] = []
    seen = set()
    for group in groups:
        for item in group:
            name = _clean_text(item.get("name"))
            if not name:
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            performer = {"name": name}
            if item.get("url"):
                performer["url"] = item["url"]
            result.append(performer)
    return result


def _names(items: Iterable[Dict[str, str]]) -> List[str]:
    return [item["name"] for item in items if item.get("name")]


def _without_empty(data: Dict[str, Any]) -> Dict[str, Any]:
    return {
        key: value for key, value in data.items()
        if value not in (None, "", [], {})
    }


# ---------------------------------------------------------------------------
# Duration / date helpers
# ---------------------------------------------------------------------------


def _parse_duration(value: Any) -> Optional[int]:
    """Parse seconds, ``MM:SS``/``HH:MM:SS`` or ``33min 52sec`` text."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return int(value) or None

    text = _clean_text(value)
    if not text:
        return None
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return int(float(text)) or None

    iso = re.fullmatch(
        r"P?(?:(\d+(?:\.\d+)?)D)?"
        r"(?:T?(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?"
        r"(?:(\d+(?:\.\d+)?)S)?)?",
        text,
        re.I,
    )
    if iso and any(iso.groups()):
        days, hours, minutes, seconds = (
            float(part or 0) for part in iso.groups())
        return int(days * 86400 + hours * 3600 + minutes * 60 + seconds) or None

    if ":" in text:
        numbers = []
        for part in text.split(":"):
            digits = re.search(r"\d+", part)
            if not digits:
                return None
            numbers.append(int(digits.group(0)))
        total = 0
        for number in numbers:
            total = total * 60 + number
        return total or None

    units = {
        "h": 3600, "hr": 3600, "hrs": 3600, "hour": 3600, "hours": 3600,
        "m": 60, "min": 60, "mins": 60, "minute": 60, "minutes": 60,
        "s": 1, "sec": 1, "secs": 1, "second": 1, "seconds": 1,
    }
    parts = re.findall(
        r"(\d+(?:\.\d+)?)\s*"
        r"(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b",
        text,
        re.I,
    )
    if parts:
        total = sum(float(amount) * units[unit.lower()] for amount, unit in parts)
        return int(total) or None
    return None


_DATE_FORMATS = (
    "%d %B %Y",
    "%d %b %Y",
    "%d %B, %Y",
    "%d %b, %Y",
    "%B %d, %Y",
    "%b %d, %Y",
    "%Y/%m/%d",
    "%Y.%m.%d",
    "%d/%m/%Y",
)


def _relative_date(value: Any, now: Optional[_dt.datetime] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    text = text.casefold()
    now = now or _now()
    if text in {"today", "just now"}:
        return now.date().isoformat()
    if text == "yesterday":
        return (now.date() - _dt.timedelta(days=1)).isoformat()

    match = re.search(
        r"\b(\d+|an?|one)\s+"
        r"(second|minute|hour|day|week|month|year)s?\s+ago\b",
        text,
    )
    if not match:
        return None
    amount_text, unit = match.groups()
    amount = 1 if amount_text in {"a", "an", "one"} else int(amount_text)
    moments = {
        "second": _dt.timedelta(seconds=amount),
        "minute": _dt.timedelta(minutes=amount),
        "hour": _dt.timedelta(hours=amount),
        "day": _dt.timedelta(days=amount),
        "week": _dt.timedelta(weeks=amount),
        "month": _dt.timedelta(days=30 * amount),
        "year": _dt.timedelta(days=365 * amount),
    }
    return (now - moments[unit]).date().isoformat()


def _date(value: Any, now: Optional[_dt.datetime] = None) -> Optional[str]:
    text = _clean_text(value)
    if not text or text.upper() in {"N/A", "UNKNOWN"}:
        return None

    match = re.search(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass

    match = re.search(r"\b(\d{4})(\d{2})(\d{2})\b", text)
    if match:
        year, month, day = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass

    match = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", text)
    if match:
        day, month, year = match.groups()
        try:
            return _dt.date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass

    for fmt in _DATE_FORMATS:
        try:
            return _dt.datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue

    return _relative_date(text, now)


def _country_code(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    parts = [part.strip() for part in text.split(",") if part.strip()]
    candidates = [text] + list(reversed(parts))
    for candidate in candidates:
        mapped = COUNTRY_MAP.get(candidate.casefold())
        if mapped:
            return mapped
    if parts and len(parts[0]) == 2 and parts[0].isalpha():
        return parts[0].upper()
    return None


def _as_int(value: Any) -> Optional[int]:
    match = re.search(r"\d+", str(value or ""))
    if not match:
        return None
    number = int(match.group(0))
    return number if number > 0 else None


def _height_cm(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    metric = re.search(r"\(\s*(\d+(?:\.\d+)?)\s*m\s*\)", text, re.I)
    if metric:
        return round(float(metric.group(1)) * 100)
    imperial = re.search(
        r"(\d+)\s*(?:ft|feet|foot|')\s*[, ]?\s*(\d+)?\s*"
        r"(?:in|inch|inches|\")?",
        text, re.I)
    if imperial:
        feet = int(imperial.group(1))
        inches = int(imperial.group(2) or 0)
        return round((feet * 12 + inches) * 2.54)
    centimetres = re.search(r"(\d+(?:\.\d+)?)\s*cm", text, re.I)
    if centimetres:
        return round(float(centimetres.group(1)))
    return None


def _weight_kg(value: Any) -> Optional[int]:
    text = _clean_text(value)
    if not text:
        return None
    metric = re.search(r"\(\s*(\d+(?:\.\d+)?)\s*kg\s*\)", text, re.I)
    if metric:
        return round(float(metric.group(1)))
    pounds = re.search(r"(\d+(?:\.\d+)?)\s*(?:lb|lbs|pounds?)", text, re.I)
    if pounds:
        return round(float(pounds.group(1)) * 0.45359237)
    kilograms = re.search(r"(\d+(?:\.\d+)?)\s*kg", text, re.I)
    if kilograms:
        return round(float(kilograms.group(1)))
    return None


# ---------------------------------------------------------------------------
# Tolerant flashvars parser (mirrors the yt-dlp KVS plugin)
# ---------------------------------------------------------------------------

_SKIP = object()


def _skip_js_string(text, index):
    quote = text[index]
    index += 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == quote:
            return index + 1
        index += 1
    return index


def _parse_js_string(text, index):
    quote = text[index]
    index += 1
    out = []
    while index < len(text):
        char = text[index]
        if char == "\\" and index + 1 < len(text):
            escaped = text[index + 1]
            replacements = {
                "n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f",
                "v": "\v", "0": "\0", "\n": "",
            }
            if escaped in replacements:
                out.append(replacements[escaped])
                index += 2
            elif escaped == "x" and index + 3 < len(text):
                try:
                    out.append(chr(int(text[index + 2:index + 4], 16)))
                except ValueError:
                    out.append(escaped)
                index += 4
            elif escaped == "u" and index + 5 < len(text):
                try:
                    out.append(chr(int(text[index + 2:index + 6], 16)))
                except ValueError:
                    out.append(escaped)
                index += 6
            else:
                out.append(escaped)
                index += 2
        elif char == quote:
            return "".join(out), index + 1
        else:
            out.append(char)
            index += 1
    return "".join(out), index


def _skip_ws(text, index):
    while index < len(text):
        if text[index].isspace():
            index += 1
        elif text.startswith("//", index):
            newline = text.find("\n", index + 2)
            if newline < 0:
                return len(text)
            index = newline + 1
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                return len(text)
            index = end + 2
        else:
            break
    return index


def _skip_expression(text, index):
    depth = 0
    while index < len(text):
        char = text[index]
        if char in "\"'":
            index = _skip_js_string(text, index)
            continue
        if char in "([{":
            depth += 1
        elif char in ")]}":
            if depth == 0:
                return index
            depth -= 1
        elif char == "," and depth == 0:
            return index
        index += 1
    return index


def _parse_js_value(text, index):
    index = _skip_ws(text, index)
    if index >= len(text):
        return _SKIP, index

    char = text[index]
    if char in "\"'":
        value, index = _parse_js_string(text, index)
        after = _skip_ws(text, index)
        if after < len(text) and (
            text[after] in "+-*/%&|^?(["
            or text.startswith(("//", "/*"), after)
        ):
            return _SKIP, _skip_expression(text, after)
        return value, index

    if char in "[{":
        return _SKIP, _skip_expression(text, index)

    number = re.match(
        r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", text[index:])
    if number:
        raw = number.group(0)
        after = _skip_ws(text, index + len(raw))
        if after < len(text) and text[after] in "+-*/%&|^?([":
            return _SKIP, _skip_expression(text, after)
        try:
            value = int(raw) if re.fullmatch(r"-?\d+", raw) else float(raw)
        except ValueError:
            value = raw
        return value, index + len(raw)

    for literal, value in (("true", True), ("false", False), ("null", None)):
        if text.startswith(literal, index):
            after = index + len(literal)
            if after >= len(text) or not (
                text[after].isalnum() or text[after] in "_$"
            ):
                return value, after

    return _SKIP, _skip_expression(text, index)


def _parse_flashvars(block: str) -> Dict[str, Any]:
    """Parse a KVS flashvars object into a dict of scalar values."""
    block = block.strip()
    if block.startswith("{") and block.endswith("}"):
        block = block[1:-1]

    data: Dict[str, Any] = {}
    index = 0
    length = len(block)
    while index < length:
        index = _skip_ws(block, index)
        if index >= length:
            break

        if block[index] in "\"'":
            key, index = _parse_js_string(block, index)
        else:
            key_match = re.match(r"[A-Za-z_$][\w$]*", block[index:])
            if not key_match:
                index = _skip_expression(block, index)
                if index < length and block[index] == ",":
                    index += 1
                continue
            key = key_match.group(0)
            index += len(key)

        index = _skip_ws(block, index)
        if index >= length or block[index] != ":":
            index = _skip_expression(block, index)
            if index < length and block[index] == ",":
                index += 1
            continue

        value, index = _parse_js_value(block, index + 1)
        if value is not _SKIP:
            data[key] = value

        index = _skip_ws(block, index)
        if index < length and block[index] == ",":
            index += 1
        elif index < length:
            index = _skip_expression(block, index)
            if index < length and block[index] == ",":
                index += 1
    return data


def _extract_balanced(text: str, start: int) -> Optional[str]:
    depth = 0
    index = start
    while index < len(text):
        char = text[index]
        if char in "\"'":
            index = _skip_js_string(text, index)
            continue
        if text.startswith("//", index):
            newline = text.find("\n", index + 2)
            if newline < 0:
                return None
            index = newline + 1
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                return None
            index = end + 2
            continue
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start:index + 1]
        index += 1
    return None


def _find_flashvars(webpage: str) -> Optional[Dict[str, Any]]:
    best = None
    best_score = -1

    def consider(block: Optional[str]) -> None:
        nonlocal best, best_score
        if not block:
            return
        parsed = _parse_flashvars(block)
        if not parsed.get("video_url") and not parsed.get("video_id"):
            return
        score = sum(
            1 for key in parsed
            if re.fullmatch(r"video_(?:url|alt_url\d*)", str(key)))
        if score > best_score:
            best, best_score = parsed, score

    for match in re.finditer(
            r"(?s)\bvar\s+flashvars\s*=\s*\{|\bflashvars\s*=\s*\{",
            webpage):
        consider(_extract_balanced(webpage, match.end() - 1))

    if best is None:
        # Embed pages name the player config after a random token, for
        # example ``var t1f47d1c5e7 = { video_id: ... }``.  Accept the first
        # object that actually carries player fields.
        for match in re.finditer(
                r"(?s)\bvar\s+[A-Za-z_$][\w$]*\s*=\s*\{", webpage):
            consider(_extract_balanced(webpage, match.end() - 1))
            if best is not None:
                break
    return best


# ---------------------------------------------------------------------------
# Scene parsing
# ---------------------------------------------------------------------------


def _json_ld_objects(html_text: str, type_name: str) -> Iterable[Dict[str, Any]]:
    """Yield JSON-LD objects of *type_name* from an HTML page."""
    for match in re.finditer(
        r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>'
        r"(.*?)</script>",
        html_text,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        candidates = data if isinstance(data, list) else [data]
        for candidate in candidates:
            if (isinstance(candidate, dict)
                    and str(candidate.get("@type", "")).casefold()
                    == type_name.casefold()):
                yield candidate


def _gayxnow_models(html_text: str, base: str) -> List[Dict[str, str]]:
    """Read the scene cast from the VideoObject JSON-LD actor list."""
    for data in _json_ld_objects(html_text, "VideoObject"):
        actors = data.get("actor") or []
        if isinstance(actors, dict):
            actors = [actors]
        models = []
        for actor in actors:
            if not isinstance(actor, dict):
                continue
            name = _clean_text(actor.get("name"))
            if not name:
                continue
            model = {"name": name}
            url = _absolute_url(base, actor.get("url"))
            if url:
                model["url"] = url
            models.append(model)
        if models:
            return models
    return []


def _video_ld_object(html_text: str) -> Dict[str, Any]:
    """Return the first VideoObject anywhere in the page's JSON-LD."""
    for match in re.finditer(
        r'<script\b[^>]*\btype\s*=\s*'
        r'(?:["\']application/ld\+json["\']|application/ld\+json)[^>]*>'
        r"(.*?)</script>",
        html_text,
        re.S | re.I,
    ):
        try:
            data = json.loads(match.group(1).strip())
        except (TypeError, ValueError):
            continue
        stack = [data]
        while stack:
            node = stack.pop(0)
            if isinstance(node, list):
                stack.extend(node)
                continue
            if not isinstance(node, dict):
                continue
            if str(node.get("@type", "")).casefold() == "videoobject":
                return node
            stack.extend(node.values())
    return {}


def _pornoreino_models(html_text: str, base: str) -> List[Dict[str, str]]:
    """Read the scene cast from the VideoObject JSON-LD or the page cast row."""
    models: List[Dict[str, str]] = []
    data = _video_ld_object(html_text)
    actors = data.get("actor") or []
    if isinstance(actors, dict):
        actors = [actors]
    for actor in actors:
        if not isinstance(actor, dict):
            continue
        name = _clean_text(actor.get("name"))
        if not name:
            continue
        model = {"name": name}
        url = _absolute_url(base, actor.get("url"))
        if url:
            model["url"] = url
        models.append(model)
    if not models:
        block = _match(
            html_text, r'<span class="pornstars[^"]*">(.*?)</span>')
        models = _anchors(block or "", "/pornstar/", base)
    return models


def _pornbimbo_models(html_text: str, base: str) -> List[Dict[str, str]]:
    """Read the scene cast from the tab's ``Pornstars:`` row."""
    block = _match(html_text, r"Pornstars:\s*(.*?)</div>")
    return _anchors(block or "", "/models/", base)


def _xxxi_models(html_text: str, base: str) -> List[Dict[str, str]]:
    """Read linked models from the scene's info-content row."""
    models: List[Dict[str, str]] = []
    for match in re.finditer(
            r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
        attrs, inner = match.groups()
        if not re.search(r'class="[^"]*\blink\b', attrs, re.I):
            continue
        href = _attr(match.group(0), "href")
        if not href or "/model/" not in href:
            continue
        name_block = _match(
            inner, r'<span class="name">(.*?)</span>')
        name = _clean_text(name_block)
        url = _absolute_url(base, href)
        if name and url:
            models.append({"name": name, "url": url})
    return models


def _inxxx_primary_block(html_text: str) -> str:
    return _match(
        html_text, r'<div class="primary-tags-content">(.*?)</div>') or ""


def _inxxx_models(html_text: str, base: str) -> List[Dict[str, str]]:
    return _anchors(_inxxx_primary_block(html_text), "/pornstars/", base)


def _inxxx_tags(html_text: str, base: str) -> List[str]:
    return _names(_anchors(_inxxx_primary_block(html_text), "/tags/", base))


def _xcafe_models(html_text: str, base: str) -> List[Dict[str, str]]:
    """Read scene cast from the schema.org actor links."""
    models: List[Dict[str, str]] = []
    for match in re.finditer(
            r'(<a\b[^>]*\bitemprop="actor"[^>]*>)(.*?)</a>',
            html_text, re.S | re.I):
        opening, inner = match.groups()
        href = _attr(opening, "href")
        name = _clean_text(_match(
            inner, r'<meta\b[^>]*\bitemprop="name"[^>]*\bcontent="([^"]*)"'))
        if not name:
            name = _clean_text(re.sub(r"<[^>]+>", " ", inner))
        url = _absolute_url(base, href)
        if not url:
            url = _absolute_url(base, _match(
                inner,
                r'<meta\b[^>]*\bitemprop="url"[^>]*\bcontent="([^"]*)"'))
        if name:
            model = {"name": name}
            if url:
                model["url"] = url
            models.append(model)
    return models


def _xcafe_categories(html_text: str) -> List[str]:
    value = _match(
        html_text, r'video_categories_title\s*:\s*"([^"]*)"')
    if value:
        return _split_list(value)
    return [
        _clean_text(value)
        for value in re.findall(
            r'<meta\b[^>]*\bitemprop="genre"[^>]*\bcontent="([^"]*)"',
            html_text, re.I)
        if _clean_text(value)
    ]


def _xcafe_tags(html_text: str) -> List[str]:
    value = _match(html_text, r'video_tags_title\s*:\s*"([^"]*)"')
    return _split_list(value) if value else []


def _okxxx_names(value: Any) -> List[str]:
    if isinstance(value, str):
        raw = [value]
    elif isinstance(value, (list, tuple)):
        raw = list(value)
    else:
        raw = []
    names: List[str] = []
    for item in raw:
        if isinstance(item, dict):
            item = item.get("name") or item.get("title")
        name = _clean_text(item)
        if name and name.casefold() not in {n.casefold() for n in names}:
            names.append(name)
    return names


def _okxxx_setup(tag: str) -> Dict[str, Any]:
    setup = _attr(tag, "data-setup")
    if not setup:
        return {}
    try:
        data = json.loads(html.unescape(setup))
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _okxxx_models(html_text: str, base: str) -> List[Dict[str, str]]:
    """Read linked models from the info block, with JSON-LD as fallback."""
    models: List[Dict[str, str]] = []
    seen = set()

    def add(name: Any, url: Any = None) -> None:
        clean = _clean_text(name)
        if not clean or clean.casefold() in seen:
            return
        seen.add(clean.casefold())
        model: Dict[str, str] = {"name": clean}
        absolute = _absolute_url(base, url)
        if absolute and is_model_url("okxxx", absolute):
            model["url"] = absolute
        models.append(model)

    for match in re.finditer(
            r'<a\b([^>]*\bclass="[^"]*\bjs-thumb_model\b[^"]*"[^>]*)>'
            r"(.*?)</a>",
            html_text, re.S | re.I):
        attrs, inner = match.groups()
        tag = "<a " + attrs + ">"
        setup = _okxxx_setup(tag)
        href = _attr(tag, "href") or setup.get("url")
        add(setup.get("title") or _clean_text(inner), href)

    data = _video_ld_object(html_text)
    for name in _okxxx_names(data.get("actor")):
        add(name)
    return models


def _okxxx_tags(html_text: str, base: str) -> List[str]:
    """Read tag names from the info block, with JSON-LD keywords fallback."""
    tags: List[str] = []
    seen = set()
    for match in re.finditer(
            r'<a\b([^>]*\bclass="[^"]*\bjs-thumb_tags\b[^"]*"[^>]*)>'
            r"(.*?)</a>",
            html_text, re.S | re.I):
        attrs, inner = match.groups()
        tag = "<a " + attrs + ">"
        setup = _okxxx_setup(tag)
        name = _clean_text(setup.get("title"))
        if not name:
            name = _clean_text(inner)
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            tags.append(name)
    if not tags:
        data = _video_ld_object(html_text)
        for name in _okxxx_names(data.get("keywords")):
            if name.casefold() not in seen:
                seen.add(name.casefold())
                tags.append(name)
    return tags


def _okxxx_studio(
        html_text: str, base: str) -> Optional[Dict[str, str]]:
    for match in re.finditer(
            r'<a\b([^>]*\bclass="[^"]*\bjs-thumb_dvd\b[^"]*"[^>]*)>',
            html_text, re.I):
        tag = "<a " + match.group(1) + ">"
        setup = _okxxx_setup(tag)
        name = _clean_text(setup.get("title"))
        url = _absolute_url(base, _attr(tag, "href") or setup.get("url"))
        if name:
            studio: Dict[str, str] = {"name": name}
            if url:
                studio["url"] = url
            return studio

    block = _match(html_text, r'<div class="video-info">(.*?)<div class="right-')
    link = _match(
        block or "",
        r'(<a\b[^>]*\bhref="[^"]*/sites/[^"]*"[^>]*>)')
    if link:
        name = _clean_text(
            _okxxx_setup(link).get("title") or _match(
                link, r'title="([^"]+)"'))
        url = _absolute_url(base, _attr(link, "href"))
        if name:
            studio = {"name": name}
            if url:
                studio["url"] = url
            return studio

    data = _video_ld_object(html_text)
    author = data.get("author")
    if isinstance(author, list):
        author = author[0] if author else None
    if isinstance(author, dict):
        name = _clean_text(author.get("name"))
        url = _absolute_url(base, author.get("url"))
    else:
        name = _clean_text(author)
        url = None
    if name:
        studio = {"name": name}
        if url:
            studio["url"] = url
        return studio
    return None


def _scene_duration(site: str, html_text: str) -> Optional[int]:
    value = _meta(html_text, "video:duration")
    if value:
        parsed = _parse_duration(value)
        if parsed:
            return parsed
    value = _match(
        html_text, r'itemprop="duration"\s+content="([^"]+)"')
    if value:
        parsed = _parse_duration(value)
        if parsed:
            return parsed
    if site in {"okxxx", "gay0day", "pornkut"}:
        parsed = _parse_duration(_video_ld_object(html_text).get("duration"))
        if parsed:
            return parsed
    if site == "porntrex":
        value = _match(
            html_text,
            r"fa-clock-o[^>]*>\s*</i>\s*<em[^>]*>(.*?)</em>",
        )
        if value:
            return _parse_duration(value)
    if site == "xozilla":
        value = _match(html_text, r"Duration:\s*<em[^>]*>(.*?)</em>")
        if value:
            return _parse_duration(value)
    if site == "sexvid":
        value = _match(html_text, r"<span>Duration:</span>\s*([^<]+)")
        if value:
            return _parse_duration(value)
    if site == "porngem":
        value = _match(
            html_text,
            r'<div class="duration-ttl">\s*[-–]?\s*([^<]+)',
        )
        if value:
            return _parse_duration(value)
    if site == "analdin":
        value = _match(
            html_text, r'<li class="hp-duration">\s*([^<]+)')
        if value:
            return _parse_duration(value)
    if site == "xgroovy":
        value = _match(html_text, r'"duration"\s*:\s*"(PT[^"]+)"')
        if value:
            return _parse_duration(value)
    if site == "inxxx":
        value = _match(html_text, r'"duration"\s*:\s*"(PT[^"]+)"')
        if value:
            return _parse_duration(value)
    if site == "pornbimbo":
        value = _match(html_text, r"Duration:\s*<em[^>]*>(.*?)</em>")
        if value:
            return _parse_duration(value)
    if site == "teenporn24":
        value = _match(
            html_text,
            r'<i class="icon icon-time"></i>\s*<em[^>]*>(.*?)</em>',
        )
        if value:
            return _parse_duration(value)
    value = _match(
        html_text,
        r"fa-clock-o[^>]*>(?:\s*</i>)?\s*(?:<[^>]+>\s*)*([^<]+)",
    )
    return _parse_duration(value) if value else None


def _scene_date(site: str, html_text: str, flashvars: Dict[str, Any]) -> Optional[str]:
    for key in ("video_date", "date", "post_date", "release_date"):
        value = flashvars.get(key)
        if value:
            parsed = _date(value)
            if parsed:
                return parsed

    for prop in (
            "og:video:release_date", "video:release_date",
            "ya:ovs:upload_date"):
        value = _og(html_text, prop)
        if value:
            parsed = _date(value)
            if parsed:
                return parsed

    for pattern in (
        r'"datePublished"\s*:\s*"([^"]+)"',
        r'"uploadDate"\s*:\s*"([^"]+)"',
        r'itemprop="datePublished"\s+content="([^"]+)"',
        r'itemprop="uploadDate"\s+content="([^"]+)"',
        r'itemprop="dateCreated"\s+content="([^"]+)"',
    ):
        value = _match(html_text, pattern)
        if value:
            parsed = _date(value)
            if parsed:
                return parsed

    if site == "porntrex":
        value = _match(
            html_text,
            r"fa-calendar[^>]*>\s*</i>\s*<em[^>]*>(.*?)</em>",
        )
    elif site == "xozilla":
        value = _match(
            html_text,
            r"(?:Submitted|Added):\s*<em[^>]*>(.*?)</em>",
        )
    elif site == "pornbimbo":
        value = _match(
            html_text,
            r"Submitted:\s*<em[^>]*>(.*?)</em>",
        )
    elif site == "teenporn24":
        value = _match(
            html_text,
            r'<i class="icon icon-calendar"></i>\s*<em[^>]*>(.*?)</em>',
        )
    else:
        value = _match(
            html_text,
            r"<span>Added:</span>\s*([^<]+)",
        )
    return _date(value) if value else None


def _porntrex_models(html_text: str, base: str) -> List[Dict[str, str]]:
    block = _match(
        html_text,
        r'<span class="title-item">Models:</span>\s*'
        r'<div class="items-holder">(.*?)</div>',
    )
    return _anchors(block or "", "/models/", base)


def _porntrex_categories(html_text: str, base: str) -> List[str]:
    block = _match(
        html_text,
        r'<span class="title-item">Categories:</span>\s*'
        r'<div class="items-holder[^"]*">(.*?)</div>',
    )
    return _names(_anchors(block or "", "/categories/", base))


def _porntrex_tags(html_text: str, base: str) -> List[str]:
    block = _match(
        html_text,
        r'<span class="title-item">Tags:</span>\s*'
        r'<div class="items-holder">(.*?)</div>',
    )
    return _names(_anchors(block or "", "/tags/", base))


def _xozilla_list(html_text: str, marker: str, base: str) -> List[str]:
    pattern = (
        rf"{re.escape(marker)}\s*:?\s*"
        rf"((?:<a\b[^>]*href=\"[^\"]*/{re.escape(marker.lower())}/[^\"]*\"[^>]*>.*?</a>\s*)+)"
    )
    block = _match(html_text, pattern)
    if not block:
        # The live markup is "Categories:" followed by anchors, without a
        # wrapping container.  Fall back to scanning only the next few KB.
        start = html_text.lower().find(marker.lower() + ":")
        if start < 0:
            return []
        segment = html_text[start:start + 20000]
        return _names(_anchors(segment.split("</div>")[0], f"/{marker.lower()}/", base))
    return _names(_anchors(block, f"/{marker.lower()}/", base))


def _xozilla_models(html_text: str, base: str) -> List[Dict[str, str]]:
    start = html_text.find("Models:")
    if start < 0:
        return []
    segment = html_text[start:start + 20000]
    return _anchors(segment.split("</div>")[0], "/models/", base)


def _xozilla_categories(html_text: str, base: str) -> List[str]:
    return _xozilla_list(html_text, "Categories", base)


def _xozilla_tags(html_text: str, base: str) -> List[str]:
    return _xozilla_list(html_text, "Tags", base)


def _labelled_anchor_block(html_text: str, label: str) -> str:
    """Return the markup after a ``Label:`` heading, up to its container end."""
    start = html_text.find(label + ":")
    if start < 0:
        return ""
    segment = html_text[start + len(label) + 1:start + 30000]
    return segment.split("</div>")[0]


def _labelled_links(
        html_text: str, label: str, href_part: str, base: str) -> List[str]:
    return _names(_anchors(
        _labelled_anchor_block(html_text, label), href_part, base))


def _labelled_models(
        html_text: str, label: str, href_part: str, base: str
        ) -> List[Dict[str, str]]:
    return _anchors(
        _labelled_anchor_block(html_text, label), href_part, base)


def _pornkut_models(html_text: str, base: str) -> List[Dict[str, str]]:
    block = _match(
        html_text, r"Models:\s*</div>(.*?)</div>\s*</div>", re.S)
    return _anchors(block or "", "/models/", base)


def _sexvid_categories(html_text: str, base: str) -> List[str]:
    block = _match(
        html_text,
        r"<span>Categories:</span>\s*<div class=\"wrap_cell\">(.*?)</li>",
    )
    return _names(_anchors(block or "", "/c/", base))


def _sexvid_models(html_text: str, base: str) -> List[Dict[str, str]]:
    block = _match(
        html_text,
        r"<span>Pornstars:</span>\s*<div class=\"wrap_cell\">(.*?)</li>",
    )
    return _anchors(block or "", "/pornstars/", base)


def _sexvid_tags(html_text: str, base: str) -> List[str]:
    # SexVid currently has no separate tag list; categories are the tags.
    return []


def _analdin_models(html_text: str, base: str) -> List[Dict[str, str]]:
    block = _match(
        html_text,
        r'<span class="hp-info-item-label">Models:</span>\s*'
        r'<div[^>]*>(.*?)</div>',
    )
    return _anchors(block or "", "/models/", base)


def _hdtube_badge(
        html_text: str, label: str, href_part: str, base: str
) -> List[Dict[str, str]]:
    block = _match(
        html_text,
        rf'<strong class="badge__label">\s*{re.escape(label)}:\s*</strong>\s*'
        r'<ul class="badge__list">(.*?)</ul>',
    )
    return _anchors(block or "", href_part, base)


def _hdtube_models(html_text: str, base: str) -> List[Dict[str, str]]:
    return _hdtube_badge(html_text, "Pornstars", "/pornstars/", base)


def _hdtube_categories(html_text: str, base: str) -> List[str]:
    return _names(_hdtube_badge(html_text, "Categories", ".porn", base))


def _xgroovy_tags(html_text: str, base: str) -> List[str]:
    block = _match(
        html_text,
        r'<div class="meta-data[^"]*"[^>]*>(.*?)</div>',
    )
    return _names(_anchors(block or "", "/tags/", base))


def _bdsmhole_datalist(
        html_text: str, title: str, href_part: str, base: str
) -> List[Dict[str, str]]:
    block = _match(
        html_text,
        rf'<div class="datalist_title">\s*{re.escape(title)}\s*</div>\s*'
        r'<div class="datalist_content">(.*?)</div>',
    )
    return _anchors(block or "", href_part, base)


def _bdsmhole_models(html_text: str, base: str) -> List[Dict[str, str]]:
    return _bdsmhole_datalist(html_text, "Pornstars", "/pornstar/", base)


def _bdsmhole_tags(html_text: str, base: str) -> List[str]:
    return _names(_bdsmhole_datalist(html_text, "Tags", "/tag/", base))


def _teenporn24_models(
        html_text: str, base: str) -> List[Dict[str, str]]:
    block = _match(
        html_text,
        r'<i class="icon icon-model"></i>(.*?)</div>',
    )
    return _anchors(block or "", "/models/", base)


def _teenporn24_urls(canonical: str, requested: str) -> List[str]:
    """Return both the canonical host and the ``mac.`` alias for a scene."""
    paths: List[str] = []
    for candidate in (canonical, requested):
        absolute = _absolute_url(canonical, candidate) or candidate
        path = urllib.parse.urlsplit(absolute).path
        if path and path not in paths:
            paths.append(path)
    urls: List[str] = []
    for host in ("teenporn24.net", "mac.teenporn24.net"):
        for path in paths:
            url = urllib.parse.urlunsplit(("https", host, path, "", ""))
            if url not in urls:
                urls.append(url)
    return urls


def _pornid_unit_block(html_text: str, label: str) -> str:
    """Return the value block of a PornID ``Label:`` row in the info tab."""
    marker = f'<div class="name">{label}:</div>'
    start = html_text.find(marker)
    if start < 0:
        return ""
    segment = html_text[start + len(marker):start + 30000]
    for end_marker in ('<div class="unit">', '<div role="tabpanel"',
                       '<div class="wrap-overflow"'):
        end = segment.find(end_marker)
        if end >= 0:
            segment = segment[:end]
            break
    return segment


def _pornid_models(html_text: str, base: str) -> List[Dict[str, str]]:
    block = _pornid_unit_block(html_text, "Models")
    return _anchors(block, "/pornstars/", base)


def _pornid_categories(html_text: str, base: str) -> List[str]:
    block = _pornid_unit_block(html_text, "Categories")
    return _names(_anchors(block, "/categories/", base))


def _studio(site: str, html_text: str, base: str) -> Optional[Dict[str, str]]:
    if site in {"ratxxx", "pornid"}:
        for data in _json_ld_objects(html_text, "VideoObject"):
            author = data.get("author")
            if isinstance(author, list):
                author = author[0] if author else None
            if not isinstance(author, dict):
                continue
            name = _clean_text(author.get("name"))
            if not name:
                continue
            studio = {"name": name}
            url = _absolute_url(base, author.get("url"))
            if url:
                studio["url"] = url
            return studio

        match = re.search(
            r'<a\b([^>]*class="[^"]*\bitem-link\b[^"]*colored[^"]*"[^>]*)>',
            html_text,
            re.I,
        )
        if match:
            href = _attr(match.group(0), "href")
            if href and "/sites/" in href:
                url = _absolute_url(base, href)
                name = _clean_text(_attr(match.group(0), "title"))
                if url and name:
                    return {"name": name, "url": url}
        if site == "pornid":
            block = _pornid_unit_block(html_text, "Channel")
            anchors = _anchors(block, "/channels/", base)
            if anchors:
                return {"name": anchors[0]["name"], "url": anchors[0]["url"]}
        return None

    if site == "xozilla":
        match = re.search(
            r"Sponsored by:\s*<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I)
        if match:
            attrs, inner = match.groups()
            href = None
            attr_match = re.search(
                r'\bhref\s*=\s*(["\'])(.*?)\1', attrs, re.I | re.S)
            if attr_match:
                href = attr_match.group(2)
            name = _clean_text(inner)
            if name:
                studio = {"name": name}
                if href:
                    url = _absolute_url(base, href)
                    if url:
                        studio["url"] = url
                return studio

        match = re.search(
            r'Presented by:\s*(?:<[^>]+>\s*)*<span>(.*?)</span>',
            html_text,
            re.S | re.I,
        )
        if match:
            name = _clean_text(match.group(1))
            if name:
                return {"name": name}
        return None

    if site == "sexvid":
        block = _match(
            html_text,
            r"<span>Channel:</span>\s*<div class=\"wrap_cell\">(.*?)</li>",
        )
        anchors = _anchors(block or "", "/group/", base)
        if anchors:
            return {"name": anchors[0]["name"], "url": anchors[0]["url"]}
        anchors = _anchors(block or "", "/sponsor/", base)
        if anchors:
            return {"name": anchors[0]["name"], "url": anchors[0]["url"]}
        return None

    if site == "bdsmhole":
        channel = _bdsmhole_datalist(
            html_text, "Channel", "/studio/", base)
        if channel:
            return {"name": channel[0]["name"], "url": channel[0]["url"]}
        return None

    if site == "pornoreino":
        data = _video_ld_object(html_text)
        for key in ("creator", "author"):
            entity = data.get(key)
            if isinstance(entity, list):
                entity = entity[0] if entity else None
            if not isinstance(entity, dict):
                continue
            name = _clean_text(entity.get("name"))
            if not name:
                continue
            url = _absolute_url(base, entity.get("url"))
            if key == "author" and url and "/estudio/" not in url:
                continue
            studio = {"name": name}
            if url:
                studio["url"] = url
            return studio
        return None

    if site == "hdtube":
        match = re.search(
            r"Channels:\s*<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I)
        if match:
            name = _clean_text(match.group(2))
            if name:
                studio = {"name": name}
                href = _attr(match.group(1), "href")
                if href:
                    url = _absolute_url(base, href)
                    if url:
                        studio["url"] = url
                return studio
        return None

    if site == "teenporn24":
        block = _match(
            html_text,
            r'<i class="icon icon-video"></i>(.*?)</div>',
        )
        anchors = _anchors(block or "", "/sites/", base)
        if anchors:
            return {"name": anchors[0]["name"], "url": anchors[0]["url"]}
        return None

    if site == "okxxx":
        return _okxxx_studio(html_text, base)

    if site == "xcafe":
        block = _match(
            html_text,
            r'<div\b[^>]*\bitemprop="productionCompany"[^>]*>(.*?)</div>',
        )
        if block:
            name = _clean_text(_itemprop_meta(block, "name"))
            if not name:
                anchor = _match(block, r'(<a\b[^>]*>)')
                name = _clean_text(_match(block, r"<a\b[^>]*>(.*?)</a>"))
            url = _absolute_url(base, _itemprop_meta(block, "url"))
            if not url:
                anchor = _match(block, r'(<a\b[^>]*>)')
                url = _absolute_url(base, _attr(anchor or "", "href"))
            if name:
                studio = {"name": name}
                if url:
                    studio["url"] = url
                return studio
        return None

    return None


def _scene_details(site: str, html_text: str, flashvars: Dict[str, Any]) -> Optional[str]:
    description = _clean_details(
        flashvars.get("video_description") or flashvars.get("description"))
    if not description:
        description = _clean_details(_og(html_text, "og:description"))
    if not description:
        description = _clean_details(_meta(html_text, "description"))
    if description and description.casefold() in GENERIC_DESCRIPTIONS.get(site, set()):
        description = None
    if site == "sleazyneasy":
        if description and re.match(
                r"(?i)^watch\s.+?\s+porn movie at sleazyneasy", description):
            description = None
        if not description:
            # The meta description is a boilerplate "Watch ... Porn Movie"
            # wrapper, while the VideoObject JSON-LD carries the real blurb.
            description = _clean_details(
                _video_ld_object(html_text).get("description"))
    if site == "trahkino" and description and re.match(
            r"(?i)^watch online porn video\s", description):
        description = None
    if site == "xxxi" and description and re.match(
            r"(?i)^porn video:\s", description):
        description = None
    if site == "inxxx" and description:
        description = re.sub(
            r"(?is)\.?\s*video duration:.*$", "", description).strip() or None
    if site == "gayxnow" and description and re.match(
            r"(?i)^watch\s.+?\s+in free hd gay porn streaming on gayxnow",
            description):
        description = None
    if site == "gay0day" and description and re.match(
            r"(?i)^watch\s.+?\s+gay porn video hd as completely free\.",
            description):
        description = None
    if site == "pornoreino":
        page_details = _clean_details(_match(
            html_text, r'<div class="description">\s*(.*?)\s*</div>'))
        if page_details:
            description = page_details

    if site == "okxxx":
        block = _video_ld_object(html_text).get("description")
        if not block:
            block = _match(
                html_text,
                r'<div class="desc"[^>]*>\s*Description:\s*(.*?)</div>',
            )
        description = _clean_details(block)

    if site == "crazyporn" and description and re.match(
            r"(?i)^crazyporn present\b", description):
        description = None
    if site == "pornoreino" and description and re.match(
            r"(?i)^watch\s.+?\s+on pornoreino\.com\s*[•|]", description):
        description = None
    if site == "teenporn24" and description:
        description = re.sub(
            r"(?i)\s*TeenPorn24\.net is the best XXX site for teen porn "
            r"lovers\.?\s*$", "", description).strip() or None

    if site == "porntrex" and not description:
        description = _clean_details(_match(
            html_text,
            r'<div class="videodesc item">.*?<em[^>]*>(.*?)</em>',
        ))
    elif site == "sexvid" and not description:
        description = _clean_details(_match(
            html_text,
            r'<div class="holder_desc">\s*<p>(.*?)</p>',
        ))
    elif site == "ratxxx" and not description:
        description = _clean_details(_match(
            html_text,
            r'<p[^>]*class="[^"]*\bdescription\b[^"]*"[^>]*>(.*?)</p>',
        ))
    elif site == "pornid" and not description:
        description = _clean_details(_match(
            html_text,
            r'<p class="text">\s*(.*?)\s*</p>',
        ))
    return description


def parse_scene(
        html_text: str, url: str, site: Optional[str] = None) -> Dict[str, Any]:
    """Convert a KVS video page into a Stash scene fragment."""
    site = _site_or_raise(site, url)
    cfg = SITES[site]
    base = cfg["base"]
    flashvars = (
        {} if site == "okxxx" else (_find_flashvars(html_text) or {})
    )
    canonical = _canonical_url(html_text, url)
    if site == "xxxi":
        canonical = _xxxi_canonical_url(html_text, url, canonical)

    title = _clean_text(flashvars.get("video_title"))
    if not title:
        title = _strip_site_suffix(_og(html_text, "og:title"), site)
    if not title:
        title = _strip_site_suffix(_document_title(html_text), site)
    if not title:
        raise ScraperError("Video has no title")

    image = None
    for key in (
        "preview_url", "poster", "poster_url", "thumbnail", "thumbnail_url",
        "thumb", "image_url", "preview_url1",
    ):
        value = flashvars.get(key)
        if value:
            image = _absolute_url(canonical, value)
            if image:
                break
    if not image:
        image = _absolute_url(canonical, _og(html_text, "og:image"))
    if not image:
        image = _absolute_url(canonical, _img_src(html_text))

    duration = _parse_duration(
        flashvars.get("duration")
        or flashvars.get("video_duration")
        or flashvars.get("length")
    )
    if not duration:
        duration = _parse_duration(_og(html_text, "og:video:duration"))
    if not duration:
        duration = _scene_duration(site, html_text)

    upload_date = _scene_date(site, html_text, flashvars)
    details = _scene_details(site, html_text, flashvars)
    if details and normalize_title(details) == normalize_title(title):
        details = None

    if site == "porntrex":
        models = _porntrex_models(html_text, canonical)
        categories = _porntrex_categories(html_text, canonical)
        tags = _porntrex_tags(html_text, canonical)
    elif site == "xozilla":
        models = _xozilla_models(html_text, canonical)
        categories = _xozilla_categories(html_text, canonical)
        tags = _xozilla_tags(html_text, canonical)
    elif site == "bdsmhole":
        models = _bdsmhole_models(html_text, canonical)
        categories = []
        tags = _bdsmhole_tags(html_text, canonical)
    elif site == "analdin":
        models = _analdin_models(html_text, canonical)
        categories = []
        tags = []
    elif site == "hdtube":
        models = _hdtube_models(html_text, canonical)
        categories = _hdtube_categories(html_text, canonical)
        tags = []
    elif site == "xxxi":
        models = _xxxi_models(html_text, canonical)
        categories = []
        tags = []
    elif site == "inxxx":
        models = _inxxx_models(html_text, canonical)
        categories = []
        tags = _inxxx_tags(html_text, canonical)
    elif site == "xgroovy":
        models = []
        categories = []
        tags = _xgroovy_tags(html_text, canonical)
    elif site == "gayxnow":
        # Cast URLs live in the VideoObject JSON-LD; categories and tags come
        # from flashvars below.
        models = _gayxnow_models(html_text, canonical)
        categories = []
        tags = []
    elif site == "gay0day":
        # Scene pages list categories and tags in the info tab; cast is not
        # exposed on the scene page itself.
        models = []
        categories = _labelled_links(
            html_text, "Categories", "/categories/", canonical)
        tags = _labelled_links(html_text, "Tags", "/tags/", canonical)
    elif site == "pornbimbo":
        # The tab carries a ``Pornstars:`` row only when an upload names cast;
        # categories and tags come from flashvars below.
        models = _pornbimbo_models(html_text, canonical)
        categories = []
        tags = []
    elif site == "love4porn":
        categories = _split_list(flashvars.get("video_categories"))
        tags = _split_list(flashvars.get("video_tags"))
        known = {name.casefold() for name in categories + tags}
        # Uploaders fill the model field with keyword spam; a real cast name
        # never repeats a category or tag verbatim.
        names = _names(
            _labelled_models(html_text, "Models", "/performers/", canonical))
        if not names:
            # Embed pages carry the cast only in flashvars.
            names = _split_list(flashvars.get("video_models"))
        models = [
            {"name": name} for name in names
            if name.casefold() not in known
        ]
    elif site == "crazyporn":
        models = _labelled_models(html_text, "Models", "/models/", canonical)
        categories = _labelled_links(
            html_text, "Categories", "/categories/", canonical)
        tags = _labelled_links(html_text, "Tags", "/tags/", canonical)
    elif site == "pornoreino":
        models = _pornoreino_models(html_text, canonical)
        categories = _split_list(flashvars.get("video_categories"))
        tags = _split_list(flashvars.get("video_tags"))
    elif site == "teenporn24":
        models = _teenporn24_models(html_text, canonical)
        categories = _split_list(flashvars.get("video_categories"))
        tags = _split_list(flashvars.get("video_tags"))
    elif site == "xcafe":
        models = _xcafe_models(html_text, canonical)
        categories = _xcafe_categories(html_text)
        tags = _xcafe_tags(html_text)
    elif site == "okxxx":
        models = _okxxx_models(html_text, canonical)
        categories = []
        tags = _okxxx_tags(html_text, canonical)
    elif site == "pornid":
        models = _pornid_models(html_text, canonical)
        categories = _pornid_categories(html_text, canonical)
        tags = _split_list(flashvars.get("video_tags"))
    elif site == "4kporn":
        models = _labelled_models(
            html_text, "Pornstars", "/models/", canonical)
        if not models:
            models = _labelled_models(
                html_text, "Models", "/models/", canonical)
        categories = []
        tags = []
    elif site == "pornkut":
        models = _pornkut_models(html_text, canonical)
        categories = []
        tags = []
    elif site in FLASHVARS_SITES:
        # These templates carry the cast/categories/tags in flashvars.
        models = []
        categories = []
        tags = []
    else:
        models = _sexvid_models(html_text, canonical)
        categories = _sexvid_categories(html_text, canonical)
        tags = _sexvid_tags(html_text, canonical)

    if not models and site not in {"love4porn", "crazyporn"}:
        models = [
            {"name": name}
            for name in _split_list(flashvars.get("video_models"))
        ]
    if not categories:
        categories = _split_list(flashvars.get("video_categories"))
    if not tags:
        tags = _split_list(flashvars.get("video_tags"))

    all_tags = _tags_from((categories, tags))
    performers = _performers_from((models,))
    if site == "sleazyneasy" and performers:
        # Sleazyneasy repeats the model name in video_tags; keep it as cast
        # rather than duplicating it as a tag.
        performer_keys = {
            normalize_title(item["name"]) for item in performers
        }
        all_tags = [
            tag for tag in all_tags
            if normalize_title(tag["name"]) not in performer_keys
        ]

    fragment = {
        "title": title,
        "url": canonical,
        "date": upload_date,
        "image": image,
        "duration": duration,
        "details": details,
        "studio": _studio(site, html_text, canonical),
        "performers": performers,
        "tags": all_tags,
    }
    if site == "teenporn24":
        fragment["urls"] = _teenporn24_urls(canonical, url)
    return _without_empty(fragment)


# ---------------------------------------------------------------------------
# Search listing parsing
# ---------------------------------------------------------------------------


def _parse_porntrex_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(
        r'(?=<div class="video-preview-screen video-item)', html_text)
    for chunk in chunks:
        if 'video-preview-screen video-item' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="(https?://(?:www\.)?porntrex\.com/video/[^"]+)"',
        )
        if not href:
            continue
        title = _match(chunk, r'<p class="inf">\s*<a\b[^>]*>(.*?)</a>')
        if not title:
            title = _match(
                chunk, r'<a\b[^>]*class="thumb[^"]*"[^>]*>\s*<img[^>]+alt="([^"]*)"')
        title = _clean_text(title)
        if not title:
            continue
        image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<div class="durations">.*?</i>\s*([^<]+)</div>'))
        date = _date(_match(
            chunk, r'<ul class="list-unstyled">\s*<li>([^<]+)</li>'))
        scene = {
            "title": title,
            "url": _absolute_url("https://www.porntrex.com/", href),
            "image": _absolute_url("https://www.porntrex.com/", image),
            "duration": duration,
            "date": date,
        }
        scenes.append(_without_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_xozilla_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
        attrs, inner = match.groups()
        if not re.search(r'class="[^"]*\bitem\b', attrs, re.I):
            continue
        attr_match = re.search(r'\bhref\s*=\s*(["\'])(.*?)\1', attrs, re.I | re.S)
        if not attr_match:
            continue
        href = html.unescape(attr_match.group(2)).strip()
        if not re.search(r"/videos/\d+/", href):
            continue
        title = _clean_text(_match(inner, r'<strong class="title">(.*?)</strong>'))
        if not title:
            title = _clean_text(_attr(match.group(0), "title"))
        if not title:
            image_tag = re.search(r"<img\b[^>]*>", inner, re.S | re.I)
            if image_tag:
                title = _clean_text(_attr(image_tag.group(0), "alt"))
        if not title:
            continue
        image = _img_src(inner)
        if not image:
            thumb = _attr(match.group(0), "thumb")
            image = thumb
        duration = _parse_duration(_match(
            inner, r'<div class="duration">(.*?)</div>'))
        scene = {
            "title": title,
            "url": _absolute_url("https://www.xozilla.com/", href),
            "image": _absolute_url("https://www.xozilla.com/", image),
            "duration": duration,
        }
        scenes.append(_without_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_sexvid_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
        attrs, inner = match.groups()
        if not re.search(r'class="[^"]*\bthumb\b[^"]*\bth\b', attrs, re.I):
            continue
        attr_match = re.search(r'\bhref\s*=\s*(["\'])(.*?)\1', attrs, re.I | re.S)
        if not attr_match:
            continue
        href = html.unescape(attr_match.group(2)).strip()
        if not re.search(r"\.html(?:[?#].*)?$", href, re.I):
            continue
        title = _clean_text(_attr(match.group(0), "title"))
        if not title:
            title = _clean_text(_match(
                inner, r'<span class="title_thumb">(.*?)</span>'))
        if not title:
            continue
        image = _img_src(inner)
        duration = _parse_duration(_match(
            inner, r'<span class="time">.*?<span>([^<]+)</span>'))
        date = _date(_match(inner, r'<span class="date">\s*(.*?)\s*</span>'))
        scene = {
            "title": title,
            "url": _absolute_url("https://www.sexvid.xxx/", href),
            "image": _absolute_url("https://www.sexvid.xxx/", image),
            "duration": duration,
            "date": date,
        }
        scenes.append(_without_empty(scene))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_pornicom_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="item video-thumb)', html_text)
    for chunk in chunks:
        if 'item video-thumb' not in chunk:
            continue
        href = _match(
            chunk,
            r'<a\s+href="(https?://(?:www\.)?pornicom\.com/videos/\d+/[^"]+)"',
        )
        if not href:
            continue
        title = _match(
            chunk,
            r'<span class="title"[^>]*>\s*<a\b[^>]*>(.*?)</a>',
        )
        if not title:
            title = _match(chunk, r'<img\b[^>]*class="[^"]*\bthumb\b[^"]*"[^>]*alt="([^"]*)"')
        title = _clean_text(title)
        if not title:
            continue
        image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<span class="time">\s*([^<]+?)\s*</span>'))
        date = _date(_match(
            chunk, r'<meta\s+itemprop="datePublished"\s+content="([^"]+)"'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url("https://www.pornicom.com/", href),
            "image": _absolute_url("https://www.pornicom.com/", image),
            "duration": duration,
            "date": date,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_vikiporn_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="thumb"\s+itemscope)', html_text)
    for chunk in chunks:
        href = _match(
            chunk,
            r'<a\b[^>]*href="(https?://(?:www\.)?vikiporn\.com/videos/\d+/[^"]+)"',
        )
        if not href:
            continue
        title = _match(chunk, r'<meta\s+itemprop="name"\s+content="([^"]*)"')
        if not title:
            title = _match(chunk, r'<span class="title">\s*<a\b[^>]*>(.*?)</a>')
        title = _clean_text(title)
        if not title:
            continue
        image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<span class="length">\s*([^<]+?)\s*</span>'))
        if duration is None:
            duration = _parse_duration(_match(
                chunk, r'<meta\s+itemprop="duration"\s+content="([^"]+)"'))
        date = _date(_match(
            chunk, r'<meta\s+itemprop="uploadDate"\s+content="([^"]+)"'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url("https://www.vikiporn.com/", href),
            "image": _absolute_url("https://www.vikiporn.com/", image),
            "duration": duration,
            "date": date,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_3movs_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="item thumb)', html_text)
    for chunk in chunks:
        if 'item thumb' not in chunk:
            continue
        href = _match(
            chunk,
            r'<a\b[^>]*href="(https?://(?:www\.)?3movs\.com/videos/\d+/[^"]+)"',
        )
        if not href:
            continue
        title = _match(chunk, r'<a\b[^>]*class="title"[^>]*>(.*?)</a>')
        if not title:
            title = _match(chunk, r'<img\b[^>]*alt="([^"]*)"')
        title = _clean_text(title)
        if not title:
            continue
        image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<div class="time">\s*([^<]+?)\s*</div>'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url("https://www.3movs.com/", href),
            "image": _absolute_url("https://www.3movs.com/", image),
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_babestube_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="item thumb")', html_text)
    for chunk in chunks:
        if 'item thumb' not in chunk:
            continue
        href = _match(
            chunk,
            r'<a\s+href="(https?://(?:www\.)?babestube\.com/videos/\d+/[^"]+)"',
        )
        if not href:
            continue
        title = _match(chunk, r'<div class="title">(.*?)</div>')
        if not title:
            title = _match(chunk, r'<a\b[^>]*title="([^"]*)"')
        title = _clean_text(title)
        if not title:
            continue
        image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<div class="time">\s*([^<]+?)\s*</div>'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url("https://www.babestube.com/", href),
            "image": _absolute_url("https://www.babestube.com/", image),
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_sleazyneasy_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="thumb")', html_text)
    for chunk in chunks:
        if 'class="thumb"' not in chunk:
            continue
        href = _match(
            chunk,
            r'<a\b[^>]*href="(https?://(?:www\.)?sleazyneasy\.com/videos/\d+/[^"]*)"',
        )
        if not href:
            continue
        title = _clean_text(_match(
            chunk, r'<span class="title">\s*<a\b[^>]*>(.*?)</a>'))
        if not title:
            title = _clean_text(_match(
                chunk, r'<span class="title">(.*?)</span>'))
        if not title:
            title = _clean_text(_match(chunk, r'<img\b[^>]*\balt="([^"]*)"'))
        if not title:
            continue
        image = _match(chunk, r'data-original="([^"]+)"')
        if not image:
            image = _match(chunk, r'data-poster="([^"]+)"')
        if not image:
            image = _match(chunk, r'<img\b[^>]*\bsrc="([^"]+)"')
        duration = _parse_duration(_match(
            chunk,
            r'<span class="length">\s*(?:<i>)?\s*([^<]+?)\s*(?:</i>)?\s*</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(SITES["sleazyneasy"]["base"], href),
            "image": _absolute_url(SITES["sleazyneasy"]["base"], image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_porngem_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    marker = 'id="list_videos_videos_list_search_result_items"'
    if marker in html_text:
        html_text = html_text.split(marker, 1)[1]
        for end_marker in ('<div class="pagination', "<footer"):
            if end_marker in html_text:
                html_text = html_text.split(end_marker, 1)[0]
                break
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="grid-item item)', html_text):
        if 'grid-item item' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="(https?://(?:www\.)?porngem\.com/videos/[^"]+-\d+/)"',
        )
        if not href:
            continue
        title = _match(chunk, r'<a\b[^>]*\btitle="([^"]*)"')
        if not title:
            title = _match(chunk, r'<span class="video-title">(.*?)</span>')
        title = _clean_text(title)
        if not title:
            continue
        image = _match(chunk, r'\bdata-original="([^"]+)"')
        if not image:
            image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<span class="duration-value">\s*([^<]+?)\s*</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(SITES["porngem"]["base"], href),
            "image": _absolute_url(SITES["porngem"]["base"], image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_ratxxx_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="th")', html_text)
    for chunk in chunks:
        if 'class="th"' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="(https?://(?:www\.)?rat\.xxx/videos/\d+/[^"]+)"',
        )
        if not href:
            continue
        title = _clean_text(_attr(
            _match(chunk, r'(<a\b[^>]*class="[^"]*th-image-link[^"]*"[^>]*>)')
            or "", "title"))
        if not title:
            title = _clean_text(_match(chunk, r'<img\b[^>]*alt="([^"]+)"'))
        if not title:
            continue
        image = _match(chunk, r'<img\b[^>]*\bsrc="([^"]+)"')
        duration = _parse_duration(_match(
            chunk, r'<span class="th-duration">\s*([^<]+?)\s*</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": href,
            "image": image,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_inxxx_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["inxxx"]["base"]
    scenes: List[Dict[str, Any]] = []
    for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
        attrs, inner = match.groups()
        classes = (_attr(match.group(0), "class") or "").split()
        if "item" not in classes:
            continue
        href = _attr(match.group(0), "href")
        if not href or "/v/" not in href:
            continue
        title = _clean_text(_match(
            inner, r'<div class="video-title">(.*?)</div>'))
        if not title:
            attr_title = _clean_text(_attr(match.group(0), "title"))
            title = re.sub(r"(?i)^porn video\s+", "", attr_title or "").strip()
        if not title:
            continue
        image = _img_src(inner)
        duration = _parse_duration(_match(
            inner, r'<div class="duration">\s*([^<]+?)\s*</div>'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(base, href),
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_xxxi_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="item\b)', html_text):
        if 'class="item' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="(https?://(?:[a-z0-9-]+\.)?xxxi\.porn/video/\d+[^"]*)"',
        )
        if not href:
            continue
        title = _clean_text(_match(
            chunk, r'<strong class="title">(.*?)</strong>'))
        if not title:
            title = _clean_text(_attr(
                _match(chunk, r'(<a\b[^>]*href="[^"]*/video/\d+[^"]*"[^>]*>)')
                or "", "title"))
        if not title:
            continue
        image = (
            _match(chunk, r'data-original="([^"]+)"')
            or _match(chunk, r'data-webp="([^"]+)"')
            or _img_src(chunk)
        )
        duration = _parse_duration(_match(
            chunk, r'<div class="duration">\s*([^<]+?)\s*</div>'))
        scenes.append(_without_empty({
            "title": title,
            "url": href,
            "image": _absolute_url(SITES["xxxi"]["base"], image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_trahkino_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["trahkino"]["base"]
    scenes: List[Dict[str, Any]] = []
    chunks = re.split(r'(?=<div class="item\s*")', html_text)
    for chunk in chunks:
        if 'class="item' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="((?:https?://(?:www\.)?trahkino\.(?:cc|net))?'
            r'/video/(?:[A-Za-z0-9]+/)?\d+/[^"]*)"',
        )
        if not href:
            continue
        href = _absolute_url(base, href)
        if not href:
            continue
        title = _clean_text(_match(chunk, r'<strong class="title">(.*?)</strong>'))
        if not title:
            title = _clean_text(_attr(
                _match(chunk, r'(<a\b[^>]*href="[^"]*/video/[^"]*"[^>]*>)')
                or "", "title"))
        if not title:
            continue
        image = _match(chunk, r'data-original="([^"]+)"')
        if not image:
            image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<div class="duration">\s*([^<]+?)\s*</div>'))
        scenes.append(_without_empty({
            "title": title,
            "url": href,
            "image": image,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_bdsmhole_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["bdsmhole"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="catalog_item")', html_text):
        if 'class="catalog_item' not in chunk:
            continue
        href = _match(chunk, r'href="(/video/[^"]+/)"')
        if not href:
            continue
        title = _match(chunk, r'<div class="media-card_title">(.*?)</div>')
        if not title:
            title = _match(chunk, r'<img\b[^>]*\balt="([^"]+)"')
        title = _clean_text(title)
        if not title:
            continue
        image = _match(chunk, r'\bdata-original="([^"]+)"')
        if not image:
            image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk,
            r'#i-clock.*?<span class="stats_item_value">\s*([^<]+?)\s*</span>',
        ))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(base, href),
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_analdin_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    return _parse_kvs_card_list(html_text, "analdin", limit)


def _parse_xgroovy_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    return _parse_kvs_card_list(html_text, "xgroovy", limit)


def _parse_pornbimbo_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["pornbimbo"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="item\b)', html_text):
        if 'class="item' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="(https?://(?:www\.)?pornbimbo\.com/video/\d+/[^"]*)"',
        )
        if not href:
            continue
        title = _clean_text(
            _match(chunk, r'<strong class="title">(.*?)</strong>'))
        if not title:
            title = _clean_text(_attr(
                _match(
                    chunk,
                    r'(<a\b[^>]*href="https?://(?:www\.)?pornbimbo\.com/'
                    r'video/\d+/[^"]*"[^>]*>)',
                ) or "",
                "title",
            ))
        if not title:
            title = _clean_text(_attr(chunk, "alt"))
        if not title:
            continue
        image = (
            _match(chunk, r'data-original="([^"]+)"')
            or _img_src(chunk)
        )
        duration = _parse_duration(
            _match(chunk, r'<div class="duration">\s*([^<]+?)\s*</div>'))
        scenes.append(_without_empty({
            "title": title,
            "url": href,
            "image": _absolute_url(base, image),
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_kvs_card_list(
        html_text: str, site: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES[site]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="item\b)', html_text):
        if 'class="item' not in chunk:
            continue
        href = _match(chunk, r'href="([^"]*/videos/[^"]+)"')
        if not href:
            continue
        title = _clean_text(
            _match(chunk, r'<strong class="title">(.*?)</strong>'))
        if not title:
            title = _clean_text(
                _match(chunk, r'<a[^>]*class="[^"]*card__title[^"]*"[^>]*>(.*?)</a>'))
        if not title:
            title = _clean_text(
                _match(chunk, r'<span class="title">\s*(.*?)\s*</span>'))
        if not title:
            title = _clean_text(
                _match(chunk, r'<a\b[^>]*\btitle="([^"]+)"'))
        if not title:
            title = _clean_text(_attr(chunk, "alt"))
        if not title:
            continue
        image = (
            _match(chunk, r'data-original="([^"]+)"')
            or _match(chunk, r'<img[^>]+src="(https?://[^"]+)"')
        )
        duration = _parse_duration(
            _match(chunk, r'<div class="duration">\s*([^<]+)')
            or _match(chunk, r'<span class="card__flag">\s*([^<]+)'))
        scenes.append({
            "title": title,
            "url": _absolute_url(base, href),
            "image": _absolute_url(base, image),
            "duration": duration,
        })
        if len(scenes) >= limit:
            break
    return scenes


def _parse_gay0day_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["gay0day"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="item\b)', html_text):
        if 'class="item' not in chunk:
            continue
        href = _match(chunk, r'href="([^"]*/videos/[^"]+)"')
        if not href:
            continue
        title = _clean_text(
            _match(chunk, r'<strong class="title">(.*?)</strong>'))
        if not title:
            title = _clean_text(_match(chunk, r'<img\b[^>]*\balt="([^"]*)"'))
        if not title:
            continue
        image = _img_src(chunk)
        duration = _parse_duration(
            _match(chunk, r'<span class="is-hd">\s*([^<]+?)\s*</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(base, href),
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_gayxnow_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["gayxnow"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(
            r'(?=<div class="thumb[^"]*vxg-thumb-card)', html_text):
        if "vxg-thumb-card" not in chunk:
            continue
        tag = _match(
            chunk,
            r'(<div class="thumb[^"]*vxg-thumb-card[^"]*"[^>]*>)',
        )
        if not tag:
            continue
        href = _attr(tag, "data-video-url")
        if not href:
            continue
        title = _clean_text(_attr(tag, "data-video-title"))
        if not title:
            title = _clean_text(_match(tag, r'\btitle="([^"]*)"'))
        if not title:
            continue
        image = _match(chunk, r'<img\b[^>]*\bsrc="(https?://[^"]+)"')
        duration = _parse_duration(_attr(tag, "data-vxg-duration"))
        date = _date(_match(chunk, r'<time\b[^>]*datetime="([^"]+)"'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(base, href),
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
            "date": date,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_pornoreino_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["pornoreino"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="item\b)', html_text):
        if 'class="item' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="((?:https?://[^"]*pornoreino\.com)?/videos/[^"]+)"',
        )
        if not href:
            continue
        title = _clean_text(
            _match(chunk, r'<strong class="title">(.*?)</strong>'))
        if not title:
            link = _match(
                chunk,
                r'(<a\b[^>]*href="(?:https?://[^"]*pornoreino\.com)?/videos/'
                r'[^"]+"[^>]*>)',
            )
            title = _clean_text(_attr(link or "", "title"))
        if not title:
            continue
        image = (
            _match(chunk, r'data-original="([^"]+)"')
            or _match(chunk, r'data-src="(https?://[^"]+)"')
            or _match(chunk, r'<img[^>]+src="(https?://[^"]+)"')
        )
        duration = _parse_duration(_match(
            chunk, r'<div class="duration">\s*([^<]+)'))
        if not duration:
            duration = _parse_duration(_match(
                chunk, r'<span class="duration">\s*([^<]+)'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(base, href),
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_xcafe_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["xcafe"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(
            r'(?=<li\b[^>]*\bdata-video_id=)', html_text):
        if "data-video_id=" not in chunk:
            continue
        href = _match(chunk, r'<a\b[^>]*\bhref="([^"]+)"')
        if not href:
            continue
        url = _absolute_url(base, href)
        if not url or not is_scene_url("xcafe", url):
            continue
        title = _clean_text(_match(
            chunk, r'<span class="title">(.*?)</span>'))
        if not title:
            image_tag = _match(chunk, r'(<img\b[^>]*>)')
            title = _clean_text(_attr(image_tag or "", "alt"))
        if not title:
            continue
        image = _match(chunk, r'<img\b[^>]*\bsrc="([^"]+)"')
        if not image:
            image_path = _match(chunk, r'data-rotator-path="([^"]+)"')
            default_image = _match(chunk, r'data-default-image="([^"]+)"')
            if image_path and default_image:
                image = (
                    image_path.rstrip("/") + "/" + default_image + ".jpg")
        duration = _parse_duration(_match(
            chunk, r'<span class="time">\s*([^<]+)'))
        scenes.append(_without_empty({
            "title": title,
            "url": url,
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_okxxx_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["okxxx"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(
            r'(?=<div class="[^"]*\bitem\b[^"]*\bthumb-bl-video\b)',
            html_text):
        link = _match(
            chunk,
            r'(<a\b[^>]*\bhref="[^"]*/video/(?P<id>\d+)/[^"]*"[^>]*>)',
        )
        if not link:
            continue
        href = _attr(link, "href")
        url = _absolute_url(base, href)
        if not url or not is_scene_url("okxxx", url):
            continue
        title = _clean_text(_attr(link, "title"))
        if not title:
            title = _clean_text(_attr(
                _match(chunk, r'(<img\b[^>]*>)') or "", "alt"))
        if not title:
            continue
        image = (
            _match(chunk, r'<img\b[^>]*\bdata-original="([^"]+)"')
            or _img_src(chunk)
        )
        duration = _parse_duration(_match(
            chunk,
            r'fa-clock-o[^>]*>\s*</i>\s*<span>\s*([^<]+?)\s*</span>',
        ))
        if not duration:
            duration = _parse_duration(_match(
                chunk, r'<span class="duration_item">\s*([^<]+?)\s*</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": url,
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def _parse_pornid_list(html_text: str, limit: int) -> List[Dict[str, Any]]:
    base = SITES["pornid"]["base"]
    scenes: List[Dict[str, Any]] = []
    for chunk in re.split(r'(?=<div class="thumb">)', html_text):
        if '<div class="thumb">' not in chunk:
            continue
        href = _match(
            chunk,
            r'href="(https?://(?:www\.)?pornid\.(?:xxx|tv)/'
            r'[^"/]+\.html)"',
        )
        if not href:
            continue
        title = _clean_text(_attr(
            _match(chunk,
                   r'(<a\b[^>]*class="[^"]*\binfo-top\b[^"]*"[^>]*>)')
            or "", "title"))
        if not title:
            title = _clean_text(_match(chunk, r'<img\b[^>]*\balt="([^"]+)"'))
        if not title:
            continue
        image = _img_src(chunk)
        duration = _parse_duration(_match(
            chunk, r'<span class="duration">\s*([^<]+?)\s*</span>'))
        scenes.append(_without_empty({
            "title": title,
            "url": _absolute_url(base, href),
            "image": _absolute_url(base, image) if image else None,
            "duration": duration,
        }))
        if limit and len(scenes) >= limit:
            break
    return scenes


def parse_scene_list(html_text: str, site: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Parse video result items from a search or model listing."""
    if site == "pornid":
        return _parse_pornid_list(html_text, limit)
    if site == "xcafe":
        return _parse_xcafe_list(html_text, limit)
    if site == "okxxx":
        return _parse_okxxx_list(html_text, limit)
    if site == "pornoreino":
        return _parse_pornoreino_list(html_text, limit)
    if site == "porntrex":
        return _parse_porntrex_list(html_text, limit)
    if site == "xozilla":
        return _parse_xozilla_list(html_text, limit)
    if site == "sexvid":
        return _parse_sexvid_list(html_text, limit)
    if site == "babestube":
        return _parse_babestube_list(html_text, limit)
    if site == "pornicom":
        return _parse_pornicom_list(html_text, limit)
    if site == "vikiporn":
        return _parse_vikiporn_list(html_text, limit)
    if site == "3movs":
        return _parse_3movs_list(html_text, limit)
    if site == "sleazyneasy":
        return _parse_sleazyneasy_list(html_text, limit)
    if site == "porngem":
        return _parse_porngem_list(html_text, limit)
    if site == "ratxxx":
        return _parse_ratxxx_list(html_text, limit)
    if site == "trahkino":
        return _parse_trahkino_list(html_text, limit)
    if site == "xxxi":
        return _parse_xxxi_list(html_text, limit)
    if site == "inxxx":
        return _parse_inxxx_list(html_text, limit)
    if site == "bdsmhole":
        return _parse_bdsmhole_list(html_text, limit)
    if site == "analdin":
        return _parse_analdin_list(html_text, limit)
    if site == "xgroovy":
        return _parse_xgroovy_list(html_text, limit)
    if site == "gayxnow":
        return _parse_gayxnow_list(html_text, limit)
    if site == "gay0day":
        return _parse_gay0day_list(html_text, limit)
    if site == "pornbimbo":
        return _parse_pornbimbo_list(html_text, limit)
    if site == "hdtube":
        return _parse_kvs_card_list(html_text, "hdtube", limit)
    if site in {"4kporn", "love4porn", "crazyporn", "teenporn24", "pornkut"}:
        return _parse_kvs_card_list(html_text, site, limit)
    raise ScraperError(f"Unsupported KVS site: {site!r}")


def _clean_title(value: str, site: Optional[str] = None) -> str:
    """Strip site branding and downloader suffix noise from a title."""
    text = EXTENSION_RE.sub("", (value or "").strip())
    text = re.sub(
        r"(?i)^\s*(?:[\[(]\s*\d{3,}\s*[\])]\s*|\d{5,}\s*[-_. ]+)", "", text)
    text = re.sub(
        r"(?i)(?:\s*[-_. ]*\b(?:2160p|1440p|1080p|720p|480p|360p|240p|4k|uhd)\b)+\s*$",
        "", text)
    noise = (
        r"\s*[\(\[\{]*\s*(?:www\s*[.\-]?\s*)?\b"
        r"(?:porntrex\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|xozilla\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|sexvid\b\s*(?:[.\-]?\s*(?:xxx|dot\s*xxx))?"
        r"|babestube\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|sleazyneasy\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|porngem\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|bdsmhole\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|analdin\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|xgroovy\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|gayxnow\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|love\s*4\s*porn\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|crazyporn\b\s*(?:[.\-]?\s*(?:xxx|dot\s*xxx))?"
        r"|pornoreino\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|4k\s*porn\b\s*(?:[.\-]?\s*(?:xxx|dot\s*xxx))?"
        r"|pornkut\b\s*(?:[.\-]?\s*(?:com|dot\s*com))?"
        r"|ok\s*\.?\s*xxx\b"
        r"|xxxi\b\s*(?:[.\-]?\s*(?:porn|dot\s*porn))?"
        r"|xxx\s+videos?\b)"
        r"\s*[\)\]\}]*\s*"
    )
    text = re.sub(noise, " ", text, flags=re.I)
    text = re.sub(r"[._]+", " ", text)
    text = " ".join(text.split())
    text = EDGE_SEPARATORS_RE.sub("", text)
    return text.strip()


def normalize_title(value: str) -> str:
    cleaned = (value or "").casefold().replace("&", " and ")
    return " ".join(TITLE_NOISE_RE.sub(" ", cleaned).split())


def _name_matches(found: str, wanted: str) -> bool:
    """Compare performer names, tolerating a possessive ``'s`` suffix.

    Some KVS model pages title the performer as ``Name's`` (for example
    ``Alisa Ford's``), which normalises to ``name s`` when the apostrophe is
    removed. Treat that as the same person as ``Name``.
    """
    left = normalize_title(found)
    right = normalize_title(wanted)
    if not left or not right:
        return False
    return left == right or left == f"{right} s"


def pick_best(
        items: Iterable[Dict[str, Any]], title: str) -> Optional[Dict[str, Any]]:
    """Pick the closest title match, or ``None`` below the confidence floor."""
    return _pick_best_title(items, title, normalise=normalize_title)


def _clamp_search_query(value: str,
                        max_chars: int = SEARCH_QUERY_MAX_CHARS) -> str:
    """Trim an overlong title query at a word boundary."""
    text = " ".join(str(value or "").split())
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" -_,.;:") or text[:max_chars]


def search_scenes(site: str, title: str, limit: int = 20) -> List[Dict[str, Any]]:
    """Search a site by title and return scene fragments."""
    cleaned = _clean_title(title, site) or title
    if not cleaned.strip():
        return []
    query = _clamp_search_query(cleaned.strip())
    url = SITES[site]["search_url"].format(
        query=urllib.parse.quote(query, safe=""))
    try:
        markup = http_text(url)
    except ScraperError as exc:
        # KVS sites answer 404 when a query has no results; that is a miss.
        if exc.status in (404, 410):
            return []
        raise
    return parse_scene_list(markup, site, limit=limit)


def fetch_scene(value: Any, site: Optional[str] = None) -> Dict[str, Any]:
    """Fetch and parse a scene from a URL."""
    url = str(value or "").strip()
    if not url:
        raise ScraperError("Scene URL is empty")
    site = _site_or_raise(site, url)
    if not is_scene_url(site, url):
        raise ScraperError(f"Not a {SITES[site]['name']} scene URL: {value!r}")
    fetch_url = url
    if site == "xcafe" and "/embed/" in url:
        match = SITES[site]["scene_url"].match(url)
        if match:
            fetch_url = f"{SITES[site]['base']}/{match.group('id')}/"
    if site == "okxxx" and "/embed/" in url:
        match = SITES[site]["scene_url"].match(url)
        if match:
            fetch_url = (
                f"{SITES[site]['base']}/video/{match.group('id')}/")
    markup = http_text(fetch_url)
    if site == "pornkut" and "/embed/" in fetch_url:
        canonical = _canonical_url(markup, fetch_url)
        if (canonical and canonical != fetch_url
                and is_scene_url(site, canonical)):
            markup = http_text(canonical)
            fetch_url = canonical
    scene = parse_scene(markup, fetch_url, site)
    if scene.get("image"):
        embedded = embed_image(scene["image"])
        if embedded:
            scene["image"] = embedded
        else:
            scene.pop("image", None)
    return scene


def scene_for_title(
        site: str, title: str, limit: int = 20) -> Optional[Dict[str, Any]]:
    cleaned = _clean_title(title, site)
    if not cleaned:
        return None
    results = search_scenes(site, cleaned, limit=limit)
    best = pick_best(results, cleaned)
    if not best:
        return None
    url = best.get("url")
    if url:
        try:
            return fetch_scene(url, site)
        except ScraperError:
            pass
    return best


# ---------------------------------------------------------------------------
# Performer parsing
# ---------------------------------------------------------------------------


def _parse_info_rows(html_text: str, site: str) -> Dict[str, str]:
    info: Dict[str, str] = {}
    if site == "porntrex":
        for match in re.finditer(
            r"<p>\s*(?:<i[^>]*>\s*</i>\s*)?<span>([^<:]+):</span>\s*(.*?)</p>",
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(match.group(2))
            if label and value:
                info[label.casefold()] = value
    elif site == "sexvid":
        for match in re.finditer(
            r'<div class="item_specifics">\s*'
            r'<div class="item_key">([^<]+)</div>\s*'
            r'<div class="item_value">(.*?)</div>',
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(match.group(2))
            if label and value:
                info[label.casefold()] = value
    elif site in {"trahkino", "xxxi"}:
        for match in re.finditer(
            r"<li>\s*([^:<]+):\s*<span>(.*?)</span>\s*</li>",
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if label and value:
                info[label.casefold()] = value
    elif site in {"sleazyneasy", "ratxxx"}:
        for match in re.finditer(
            r'<div class="row(?:-item)?">\s*<span class="label">([^<]+):</span>\s*'
            r'<span class="text">(.*?)</span>',
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if label and value:
                info[label.casefold()] = value
        for match in re.finditer(
            r'<div class="row">\s*([^<:]+):\s*<span>(.*?)</span>',
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(match.group(2))
            if label and value:
                info[label.casefold()] = value
    elif site == "analdin":
        for match in re.finditer(
            r"<li>\s*<span>([^<:]+):\s*</span>\s*(.*?)</li>",
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if label and value:
                info[label.casefold()] = value
        alias = _match(
            html_text, r"<strong>Alias:</strong>\s*<span>(.*?)</span>")
        if alias:
            info["aliases"] = _clean_text(alias)
    elif site in {"4kporn", "crazyporn", "pornbimbo", "pornoreino", "gay0day"}:
        for match in re.finditer(
            r"<li>\s*([^<:]+):\s*<span>(.*?)</span>\s*</li>",
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if not label or not value:
                continue
            if site == "4kporn":
                label = {
                    "hair": "hair color",
                    "eyes": "eye color",
                }.get(label.casefold(), label)
            if value.casefold() in {"n/a", "none", "-", "0"}:
                continue
            info[label.casefold()] = value
    elif site == "porngem":
        for match in re.finditer(
            r'<p class="sb-par">\s*<small>([^<:]+):</small>\s*'
            r'<span[^>]*>(.*?)</span>',
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(match.group(2))
            if label and value:
                info[label.casefold()] = value
    elif site == "hdtube":
        for match in re.finditer(
            r'<span class="info-list__title">([^<:]+):</span>\s*'
            r'<span class="info-list__value">(.*?)</span>',
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if label and value:
                info[label.casefold()] = value
    elif site == "pornid":
        for match in re.finditer(
            r'<div class="item-specifics">\s*'
            r'<div class="item-key">([^<]+)</div>\s*'
            r'<div class="item-value[^"]*">(.*?)</div>',
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if label and value:
                info[label.rstrip(":").casefold()] = value
    elif site == "gayxnow":
        for match in re.finditer(
            r'<div class="vxg-mh-det">\s*<dt>([^<:]+)</dt>\s*'
            r'<dd>(.*?)</dd>',
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1)).casefold()
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if not label or not value:
                continue
            if label in {"origin", "country", "birthplace"}:
                label = "place of birth"
            elif label == "hair":
                label = "hair color"
            info[label] = value
    return info


def _performer_name(site: str, html_text: str) -> Optional[str]:
    if site == "porntrex":
        name = _match(
            html_text,
            r'<div class="profile-model-info">.*?<h1>\s*<a[^>]*>(.*?)</a>',
        )
        if name:
            return _clean_text(name)
    if site == "sexvid":
        name = _match(
            html_text, r'<h1 class="title_person[^"]*"[^>]*>(.*?)</h1>')
        if name:
            return _clean_text(name)
    if site == "sleazyneasy":
        name = _match(
            html_text,
            r'<h1 class="title">\s*PornStar\s+(.*?)\s*(?:<|$)',
        )
        if name:
            return _clean_text(name)
    if site == "ratxxx":
        name = _match(
            html_text,
            r'<div class="model-title">\s*<h1>(.*?)</h1>',
        )
        if name:
            return _clean_text(name)
    if site in {"trahkino", "xxxi"}:
        name = _match(
            html_text,
            r'<div class="info-model">\s*<div class="headline">\s*<h2>(.*?)</h2>',
        )
        if name:
            return _clean_text(name)
    if site == "inxxx":
        name = _match(
            html_text,
            r'<div class="headline">\s*<h1>(.*?)</h1>',
        )
        if name:
            return _clean_text(name)
    if site == "porngem":
        name = _match(
            html_text, r'<h1 class="profile-name">(.*?)</h1>')
        if name:
            return _clean_text(name)
    if site == "bdsmhole":
        name = _match(html_text, r'<h1 class="title">\s*(.*?)</h1>')
        if name:
            name = re.sub(
                r"'s\s+Porn Videos\s*$", "", _clean_text(name) or "",
                flags=re.I)
            if name:
                return name
    if site == "analdin":
        name = _match(
            html_text,
            r'<div class="bm-right">\s*<div class="headline">\s*'
            r"<h2>(.*?)</h2>",
        )
        if not name:
            # The current model template drops the ``bm-right`` wrapper.
            name = _match(
                html_text,
                r'<div class="headline">\s*<h2>(.*?)</h2>',
            )
        if name:
            return _clean_text(name)
    if site == "pornbimbo":
        name = _match(
            html_text,
            r'<div class="main-container">\s*<div class="headline">\s*'
            r"<h2>(.*?)</h2>",
        )
        if name:
            return _clean_text(name)
    if site == "crazyporn":
        name = _match(
            html_text, r'<div class="headline">\s*<h2>(.*?)</h2>')
        if name:
            return _clean_text(name)
    if site == "xgroovy":
        name = _match(
            html_text, r'<h2 class="object-title">(.*?)</h2>')
        if name:
            return _clean_text(name)
    if site == "hdtube":
        name = _match(
            html_text, r'<h1 class="heading__title">(.*?)</h1>')
        if name:
            return _clean_text(name)
    if site == "pornoreino":
        name = _match(
            html_text, r'<div class="headline">\s*<h1>(.*?)</h1>')
        if not name:
            name = _match(html_text, r"<h1\b[^>]*>(.*?)</h1>")
        if name:
            name = _clean_text(name)
            name = re.sub(
                r"(?i)(?:'s|&#0?39;s|\u2019s)\s+New Videos\s*$", "", name)
            name = re.sub(
                r"(?i)(?:\s+\d{4})?:\s*Free\s+Porn\s+Videos.*$", "", name)
            name = re.sub(
                r"(?i)\s+(?:Free\s+)?(?:Porn\s+)?Videos(?:\s+XXX)?\s*$",
                "", name)
            name = _clean_text(name)
            if name:
                return name
    if site == "gayxnow":
        name = _match(
            html_text, r'<h1 class="vxg-mh-h1"[^>]*>(.*?)</h1>')
        if name:
            return _clean_text(name)
    if site == "gay0day":
        name = _match(
            html_text,
            r'<div class="headline">\s*<h2>\s*Gay actors\s+(.*?)</h2>',
        )
        if name:
            return _clean_text(name)
    if site == "teenporn24":
        name = _match(
            html_text,
            r'<div class="headline">\s*<h2>(.*?)</h2>',
        )
        if name:
            return _clean_text(name)
    if site == "xcafe":
        name = _match(
            html_text,
            r'<div class="view_block_wrapper">\s*<img\b[^>]*\balt="([^"]*)"',
        )
        if not name:
            name = _match(
                html_text,
                r'<div class="view_block_wrapper">.*?'
                r'<div class="title">(.*?)</div>',
            )
        if name:
            return _clean_text(name)
    if site == "okxxx":
        for tag in re.findall(r"<a\b[^>]*>", html_text, re.I | re.S):
            if _attr(tag, "data-type") != "model":
                continue
            setup = _okxxx_setup(tag)
            name = _clean_text(setup.get("title"))
            if name:
                return name
        h1 = _match(html_text, r"<h1\b[^>]*>(.*?)</h1>")
        if h1:
            name = re.sub(
                r"\s+(?:free\s+)?(?:porn\s+)?videos\s*$", "",
                _clean_text(h1) or "", flags=re.I)
            if name:
                return name
    if site == "pornid":
        name = _match(
            html_text,
            r'<div class="model-profile[^"]*">.*?'
            r'<h1 class="title">(.*?)</h1>',
        )
        if name:
            return _clean_text(name)
    if site == "4kporn":
        name = _match(
            html_text,
            r'<div class="block-model">.*?<img\b[^>]*\balt="([^"]*)"',
        )
        if name:
            return _clean_text(name)
    if site == "pornkut":
        name = _match(html_text, r'<h1 class="title">\s*(.*?)\s*</h1>')
        if name:
            name = re.sub(
                r"(?i)\s+New\s+porn\s+videos\s*$", "",
                _clean_text(name) or "")
            if name:
                return name

    name = _strip_site_suffix(_document_title(html_text), site)
    if not name:
        return None
    if site == "xozilla":
        name = re.sub(r"\s*-\s*\d+\s+Porn Movies\s*$", "", name, flags=re.I)
        name = re.sub(r"'s New Videos\s*$", "", name, flags=re.I)
    if site == "porntrex":
        name = re.sub(r"\s+New Porn Videos.*$", "", name, flags=re.I)
    if site in {"pornicom", "vikiporn"}:
        name = re.sub(
            r"^Most Recent\s+(.+?)\s+Porn Videos$", r"\1", name, flags=re.I)
    if site == "3movs":
        name = re.sub(r"'s\s+(?:new\s+)?Porn Videos.*$", "", name, flags=re.I)
    if site == "crazyporn":
        name = re.sub(r"'s\s+(?:New\s+)?Videos\s*$", "", name, flags=re.I)
    if site == "xcafe":
        name = re.sub(r"\s+HD\s+Porn\s+Videos\s*$", "", name, flags=re.I)
    if site == "4kporn":
        name = re.sub(
            r"(?:'s)?\s+(?:Trending\s+)?Videos\s*$", "", name, flags=re.I)
    if site == "pornoreino":
        name = re.sub(
            r"(?i)(?:\s+\d{4})?:\s*Free\s+Porn\s+Videos.*$", "", name)
        name = re.sub(
            r"(?i)\s+(?:Free\s+)?(?:Porn\s+)?Videos(?:\s+XXX)?\s*$",
            "", name)
    if site == "pornkut":
        name = re.sub(
            r"\s+(?:Free\s+)?(?:New\s+)?(?:porn\s+)?videos\s*$", "",
            name, flags=re.I)
    return _clean_text(name)


def _performer_image(site: str, html_text: str, base: str) -> Optional[str]:
    if site == "porntrex":
        block = _match(
            html_text,
            r'<div class="profile-model-info">(.*?)(?:<div class="model-btns">|</div>\s*</div>)',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "sexvid":
        block = _match(
            html_text,
            r'<div class="avatar_profile">.*?<div class="img_holder">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "sleazyneasy":
        block = _match(
            html_text,
            r'<div class="block-member block-model">.*?<div class="avatar">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "ratxxx":
        block = _match(
            html_text,
            r'<div class="model-avatar no-center">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site in {"trahkino", "xxxi"}:
        block = _match(
            html_text,
            r'<div class="block-model">.*?<div class="img-holder">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "porngem":
        block = _match(
            html_text,
            r'<div class="big-av-block">(.*?)</div>\s*</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "analdin":
        block = _match(
            html_text,
            r'<div class="model-image-holder">(.*?)</div>\s*<div class="wrap',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "crazyporn":
        block = _match(
            html_text, r'<div class="block-model">(.*?)</div>')
        return _absolute_url(base, _img_src(block or ""))
    if site == "xgroovy":
        block = _match(
            html_text,
            r'<div class="block-model">(.*?)<div class="block-inner"',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "hdtube":
        block = _match(
            html_text,
            r'<div class="model__avatar">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "gayxnow":
        block = _match(
            html_text,
            r'<div class="vxg-mh-hero">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "pornbimbo":
        block = _match(
            html_text,
            r'<div class="main-container">.*?<div class="img">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site in {"pornoreino", "gay0day"}:
        block = _match(
            html_text,
            r'<div class="block-model">.*?<div class="img">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "xcafe":
        block = _match(
            html_text,
            r'<div class="view_block_wrapper">(.*?)<div class="rating',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "okxxx":
        for tag in re.findall(r"<a\b[^>]*>", html_text, re.I | re.S):
            if _attr(tag, "data-type") != "model":
                continue
            setup = _okxxx_setup(tag)
            image = setup.get("screenshot") or setup.get("screenshot2")
            if image:
                return _absolute_url(base, image)
    if site == "pornid":
        block = _match(
            html_text,
            r'<div class="block-avatar">\s*<div class="avatar">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    if site == "4kporn":
        block = _match(
            html_text,
            r'<div class="block-model">.*?<div class="img">(.*?)</div>',
        )
        return _absolute_url(base, _img_src(block or ""))
    return None


def _performer_details(site: str, html_text: str) -> Optional[str]:
    if site == "sexvid":
        return _clean_details(_match(
            html_text,
            r'<div class="specifics">.*?<div class="text">(.*?)</div>',
        ))
    if site == "sleazyneasy":
        return _clean_details(_match(
            html_text,
            r'Bio:\s*<span>(.*?)</span>',
        ))
    if site == "porngem":
        return _clean_details(_match(
            html_text,
            r'<p class="sb-par description">(.*?)</p>',
        ))
    if site == "analdin":
        return _clean_details(_match(
            html_text,
            r'<div class="desc"[^>]*>(.*?)</div>',
        ))
    if site == "crazyporn":
        details = _clean_details(_match(
            html_text,
            r'<div class="desc"[^>]*>(.*?)</div>',
        ))
        if details and details.casefold() in {"no description", "n/a"}:
            return None
        return details
    if site == "xgroovy":
        return _clean_details(_match(
            html_text,
            r'<div class="model-desc">(.*?)</div>',
        ))
    if site == "gayxnow":
        return _clean_details(_match(
            html_text,
            r'<p class="vxg-mh-bio[^"]*"[^>]*>(.*?)</p>',
        ))
    if site == "pornbimbo":
        return _clean_details(_match(
            html_text,
            r'<div class="desc"[^>]*>(.*?)</div>',
        ))
    if site == "pornoreino":
        return _clean_details(_match(
            html_text,
            r'<div class="block-model">.*?<div class="desc"[^>]*>(.*?)</div>',
        ))
    if site == "gay0day":
        details = _clean_details(_match(
            html_text,
            r'<div class="block-model">.*?<div class="desc"[^>]*>(.*?)</div>',
        ))
        if details and details.casefold() in {"no description", "n/a"}:
            return None
        return details
    if site == "4kporn":
        details = _clean_details(_match(
            html_text,
            r'<div class="desc"[^>]*>(.*?)</div>',
        ))
        if details and details.casefold() in {"no description", "n/a"}:
            return None
        return details
    return None


def parse_performer(
        html_text: str, url: str, site: Optional[str] = None) -> Dict[str, Any]:
    """Convert a KVS model page into a Stash performer fragment."""
    site = _site_or_raise(site, url)
    base = SITES[site]["base"]
    name = _performer_name(site, html_text)
    if not name:
        raise ScraperError("Performer has no name")

    info = _parse_info_rows(html_text, site)
    aliases = info.get("aliases")
    gender = info.get("gender")
    birthdate = _date(info.get("birthday") or info.get("birth date"))
    country = _country_code(
        info.get("place of birth") or info.get("birthplace")
        or info.get("country"))
    ethnicity = info.get("ethnicity")
    hair_color = info.get("hair color")
    eye_color = info.get("eye color")

    if site in {"4kporn", "porngem", "pornoreino"}:
        height = _height_cm(info.get("height"))
        weight = _weight_kg(info.get("weight"))
    else:
        height = _as_int(info.get("height")) if info.get("height") else None
        weight = _as_int(info.get("weight")) if info.get("weight") else None

    canonical = _canonical_url(html_text, url)
    if site == "xxxi":
        canonical = _xxxi_canonical_url(html_text, url, canonical)
    fragment = {
        "name": name,
        "url": canonical,
        "image": _performer_image(site, html_text, base),
        "aliases": aliases,
        "gender": gender,
        "birthdate": birthdate,
        "country": country,
        "ethnicity": ethnicity,
        "hair_color": hair_color,
        "eye_color": eye_color,
        "height": str(height) if height else None,
        "weight": str(weight) if weight else None,
        "measurements": info.get("measurements"),
        "tattoos": info.get("tattoos"),
        "piercings": info.get("piercings"),
        "details": _performer_details(site, html_text),
    }
    return _without_empty(fragment)


def _parse_model_index(html_text: str, site: str) -> List[Dict[str, str]]:
    base = SITES[site]["base"]
    entries: List[Dict[str, str]] = []
    if site in {"porntrex", "xozilla", "pornbimbo", "gay0day"}:
        for match in re.finditer(r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
            attrs, inner = match.groups()
            if not re.search(r'class="[^"]*\bitem\b', attrs, re.I):
                continue
            href = _attr(match.group(0), "href")
            if not href or "/models/" not in href:
                continue
            if is_model_url(site, _absolute_url(base, href) or ""):
                name = _clean_text(_attr(match.group(0), "title")) or _clean_text(inner)
                url = _absolute_url(base, href)
                if name and url:
                    entries.append({"name": name, "url": url})
    elif site == "xxxi":
        for match in re.finditer(
                r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
            attrs, inner = match.groups()
            if not re.search(r'class="[^"]*\bitem\b', attrs, re.I):
                continue
            href = _attr(match.group(0), "href")
            if not href or "/model/" not in href:
                continue
            url = _absolute_url(base, href)
            if not url or not is_model_url(site, url):
                continue
            name = (
                _clean_text(_attr(match.group(0), "title"))
                or _clean_text(_match(
                    inner, r'<strong class="title">(.*?)</strong>'))
                or _clean_text(inner)
            )
            if name:
                entries.append({"name": name, "url": url})
    elif site == "trahkino":
        for match in re.finditer(
            r"<li>\s*([^:<]+):\s*<span>(.*?)</span>\s*</li>",
            html_text,
            re.S | re.I,
        ):
            label = _clean_text(match.group(1))
            value = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if label and value:
                info[label.casefold()] = value
    elif site in {"sleazyneasy", "ratxxx", "bdsmhole"}:
        if site == "sleazyneasy":
            pattern = r'<a\b([^>]*href="[^"]*/pornstars/[^"/?#]+/"[^>]*)>(.*?)</a>'
        elif site == "bdsmhole":
            pattern = r'<a\b([^>]*href="[^"]*/pornstar/[^"/?#]+/"[^>]*)>(.*?)</a>'
        else:
            pattern = r'<a\b([^>]*href="[^"]*/models/[^"/?#]+/"[^>]*)>(.*?)</a>'
        for match in re.finditer(pattern, html_text, re.S | re.I):
            href = _attr(match.group(0), "href")
            if not href or not is_model_url(site, _absolute_url(base, href) or ""):
                continue
            name = _clean_text(_attr(match.group(0), "title"))
            if not name:
                name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            url = _absolute_url(base, href)
            if name and url:
                entries.append({"name": name, "url": url})
    elif site in {"4kporn", "analdin", "xgroovy", "hdtube", "gayxnow",
                  "inxxx", "pornid", "teenporn24", "pornkut"}:
        marker = (
            "/models/" if site in {"4kporn", "analdin", "teenporn24", "pornkut"}
            else "/pornstars/")
        for match in re.finditer(
                r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
            href = _attr(match.group(0), "href")
            if not href or marker not in href:
                continue
            url = _absolute_url(base, href)
            if not url or not is_model_url(site, url):
                continue
            slug = urllib.parse.urlsplit(url).path.rstrip("/").split("/")[-1]
            if not slug or slug.isdigit() or slug.casefold() in {
                    "page", "models", "pornstars"}:
                continue
            name = _clean_text(_attr(match.group(0), "title"))
            if not name:
                name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if name and not name.startswith("..."):
                entries.append({"name": name, "url": url})
    elif site == "pornoreino":
        for match in re.finditer(
                r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
            href = _attr(match.group(0), "href")
            if not href or "/pornstar/" not in href:
                continue
            url = _absolute_url(base, href)
            if not url or not is_model_url(site, url):
                continue
            name = _clean_text(_attr(match.group(0), "title"))
            if not name:
                name = _clean_text(_match(
                    match.group(2), r'<strong class="title">(.*?)</strong>'))
            if not name:
                name = _clean_text(re.sub(r"<[^>]+>", " ", match.group(2)))
            if name:
                entries.append({"name": name, "url": url})
    elif site == "crazyporn":
        for match in re.finditer(
                r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
            href = _attr(match.group(0), "href")
            if not href or "/models/" not in href:
                continue
            url = _absolute_url(base, href)
            if not url or not is_model_url(site, url):
                continue
            name = _clean_text(_attr(match.group(0), "title"))
            if not name:
                name = _clean_text(_match(
                    match.group(2), r'<strong class="title">(.*?)</strong>'))
            if name:
                entries.append({"name": name, "url": url})
    elif site == "okxxx":
        for match in re.finditer(
                r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
            href = _attr(match.group(0), "href")
            if not href or "/models/" not in href:
                continue
            url = _absolute_url(base, href)
            if not url or not is_model_url(site, url):
                continue
            name = _clean_text(_attr(match.group(0), "title"))
            if not name:
                name = _clean_text(_attr(
                    _match(match.group(2), r'(<img\b[^>]*>)') or "", "alt"))
            if not name:
                name = _clean_text(match.group(2))
            if (not name or name.startswith("...")
                    or not re.search(r"[A-Za-z0-9]", name)):
                continue
            entries.append({"name": name, "url": url})
    elif site == "xcafe":
        for match in re.finditer(
                r"<a\b([^>]*)>(.*?)</a>", html_text, re.S | re.I):
            href = _attr(match.group(0), "href")
            if not href or "/models/" not in href:
                continue
            url = _absolute_url(base, href)
            if not url or not is_model_url(site, url):
                continue
            name = _clean_text(_match(
                match.group(2), r'<span class="title">(.*?)</span>'))
            if not name:
                name = _clean_text(_attr(match.group(0), "title"))
            if name:
                name = re.sub(
                    r"\s+Porn\s+Videos\s*$", "", name, flags=re.I)
            if name:
                entries.append({"name": name, "url": url})
    else:
        for match in re.finditer(
            r'<a\b([^>]*class="[^"]*\btitle_thumb\b[^"]*"[^>]*)>(.*?)</a>',
            html_text,
            re.S | re.I,
        ):
            href = _attr(match.group(0), "href")
            if not href or "/pornstars/" not in href:
                continue
            if is_model_url(site, _absolute_url(base, href) or ""):
                name = _clean_text(_attr(match.group(0), "title")) or _clean_text(match.group(2))
                url = _absolute_url(base, href)
                if name and url:
                    entries.append({"name": name, "url": url})

    results: List[Dict[str, str]] = []
    seen = set()
    for entry in entries:
        key = entry["url"].casefold()
        if key in seen:
            continue
        seen.add(key)
        results.append(entry)
    return results


def search_performers(site: str, name: str, limit: int = 20) -> List[Dict[str, str]]:
    """Return model index entries matching *name*, best matches first."""
    wanted = normalize_title(name)
    if not wanted:
        return []
    entries = _parse_model_index(http_text(SITES[site]["performer_index"]), site)

    matches = []
    for entry in entries:
        normalized = normalize_title(entry["name"])
        if wanted == normalized:
            rank = 0
        elif normalized.startswith(wanted):
            rank = 1
        elif wanted in normalized:
            rank = 2
        elif normalized in wanted:
            rank = 3
        else:
            continue
        matches.append((rank, entry["name"].casefold(), entry))
    matches.sort(key=lambda item: (item[0], item[1]))
    results = [entry for _, _, entry in matches[:limit]]

    if not results:
        # Model indexes are often paginated.  Try the direct slug as a
        # fallback, but only return it if the page actually exists.
        try:
            performer = fetch_performer(
                performer_url_from(site, name), site)
        except ScraperError as exc:
            if exc.status == 404:
                return []
            raise
        if _name_matches(performer.get("name", ""), name):
            return [{"name": performer["name"], "url": performer["url"]}]
    return results


def fetch_performer(value: Any, site: Optional[str] = None) -> Dict[str, Any]:
    """Fetch and parse a performer from a model URL or slug."""
    site = _site_or_raise(site, value)
    url = performer_url_from(site, value)
    return parse_performer(http_text(url), url, site)


def performer_for_name(
        site: str, name: str) -> Optional[Dict[str, Any]]:
    cleaned = (name or "").strip()
    if not cleaned:
        return None

    entries = search_performers(site, cleaned)
    for entry in entries[:5]:
        try:
            performer = fetch_performer(entry["url"], site)
        except ScraperError as exc:
            if exc.status == 404:
                continue
            raise
        if _name_matches(performer.get("name", ""), cleaned):
            return performer

    if entries:
        try:
            return fetch_performer(entries[0]["url"], site)
        except ScraperError as exc:
            if exc.status != 404:
                raise

    try:
        performer = fetch_performer(cleaned, site)
    except ScraperError as exc:
        if exc.status == 404:
            return None
        raise
    if _name_matches(performer.get("name", ""), cleaned):
        return performer
    return performer


# ---------------------------------------------------------------------------
# Stash script scraper entry point
# ---------------------------------------------------------------------------


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url:
        try:
            site = site_from_url(url)
        except ScraperError:
            site = None
        if site and is_scene_url(site, url):
            return fetch_scene(url, site)

    title = str(payload.get("title") or "")
    if not title:
        files = payload.get("files")
        if isinstance(files, list) and files and isinstance(files[0], dict):
            title = os.path.basename(str(files[0].get("path") or ""))
    if not title:
        return {}

    site = None
    if payload.get("site") in SITES:
        site = payload["site"]
    if not site:
        for candidate in SITES:
            if re.search(candidate, title, re.I):
                site = candidate
                break
    if not site:
        raise ScraperError(
            "Could not determine the KVS site from the fragment; pass a URL "
            "or include the site name in the title")

    fragment = scene_for_title(site, title)
    return fragment or {}


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    url = str(payload.get("url") or "").strip()
    if url:
        try:
            site = site_from_url(url)
        except ScraperError:
            site = None
        if site and is_model_url(site, url):
            return fetch_performer(url, site)

    name = str(payload.get("name") or "")
    if not name:
        return {}

    site = None
    if payload.get("site") in SITES:
        site = payload["site"]
    if not site:
        for candidate in SITES:
            if re.search(candidate, name, re.I):
                site = candidate
                break
    if not site:
        raise ScraperError(
            "Could not determine the KVS site from the fragment; pass a URL "
            "or include the site name in the name")

    performer = performer_for_name(site, name)
    return performer or {}


def _payload_site(payload: Dict[str, Any]) -> Optional[str]:
    site = payload.get("site")
    if site in SITES:
        return str(site)
    url = str(payload.get("url") or "").strip()
    if url:
        try:
            return site_from_url(url)
        except ScraperError:
            return None
    return None


def stash_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return fetch_scene(payload.get("url", ""))

    if action == "sceneByName":
        name = str(payload.get("name") or payload.get("title") or "")
        site = _payload_site(payload)
        if not site:
            raise ScraperError("sceneByName requires a site hint in the fragment")
        return search_scenes(site, name, limit=20)

    if action in ("sceneByFragment", "sceneByQueryFragment"):
        return _scene_from_fragment(payload)

    if action == "performerByURL":
        return fetch_performer(payload.get("url", ""))

    if action == "performerByName":
        site = _payload_site(payload)
        if not site:
            raise ScraperError("performerByName requires a site hint in the fragment")
        return search_performers(site, str(payload.get("name") or ""), limit=20)

    if action == "performerByFragment":
        return _performer_from_fragment(payload)

    raise ScraperError(f"Unsupported Stash action: {action}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_scene(args: argparse.Namespace) -> int:
    site = args.site or site_from_url(args.target)
    print(json.dumps(fetch_scene(args.target, site), indent=2, ensure_ascii=False))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    site = args.site or site_from_url(args.target)
    results = search_scenes(site, args.target, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_performer(args: argparse.Namespace) -> int:
    site = args.site or site_from_url(args.target)
    print(json.dumps(fetch_performer(args.target, site), indent=2, ensure_ascii=False))
    return 0


def _cmd_performers(args: argparse.Namespace) -> int:
    site = args.site or site_from_url(args.target)
    results = search_performers(site, args.target, limit=args.limit)
    if not results:
        print("No matches.", file=sys.stderr)
        return 1
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


def _cmd_batch(args: argparse.Namespace) -> int:
    try:
        with open(args.input, "r", encoding="utf-8") as handle:
            targets = [line.strip() for line in handle if line.strip()]
    except OSError as exc:
        raise ScraperError(f"Could not read {args.input}: {exc}") from exc

    out = sys.stdout if args.out in (None, "-") else open(args.out, "w", encoding="utf-8")
    ok = 0
    failed = 0
    try:
        for target in targets:
            if target.startswith("#"):
                continue
            try:
                fragment = fetch_scene(target)
            except ScraperError as exc:
                failed += 1
                print(f"skip {target}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(fragment, ensure_ascii=False) + "\n")
            ok += 1
    finally:
        if out is not sys.stdout:
            out.close()
    print(f"wrote {ok} scene(s), skipped {failed}", file=sys.stderr)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape KVS tube metadata (Stash-compatible fragments)."
    )
    parser.add_argument(
        "--proxy",
        help=(
            "Proxy URL, e.g. socks5h://user:pass@host:1080 "
            "(default: KVS_PROXY, HTTPS_PROXY, HTTP_PROXY or ALL_PROXY)"
        ),
    )
    parser.add_argument(
        "--site",
        choices=sorted(SITES),
        help="Site key (normally detected from the URL)",
    )
    parser.add_argument(
        "--stash",
        choices=[
            "sceneByURL",
            "sceneByName",
            "sceneByFragment",
            "sceneByQueryFragment",
            "performerByURL",
            "performerByName",
            "performerByFragment",
        ],
        help="Run as a Stash script scraper: read JSON on stdin, write JSON on stdout",
    )
    sub = parser.add_subparsers(dest="command")

    scene = sub.add_parser("scene", help="Print a scene fragment for a URL")
    scene.add_argument("target")
    scene.set_defaults(func=_cmd_scene)

    search = sub.add_parser("search", help="Search scenes by title")
    search.add_argument("target")
    search.add_argument("--limit", type=int, default=20)
    search.set_defaults(func=_cmd_search)

    performer = sub.add_parser("performer", help="Print a performer fragment for a URL/name")
    performer.add_argument("target")
    performer.set_defaults(func=_cmd_performer)

    performers = sub.add_parser("performers", help="Search performers by name")
    performers.add_argument("target")
    performers.add_argument("--limit", type=int, default=20)
    performers.set_defaults(func=_cmd_performers)

    batch = sub.add_parser("batch", help="Scrape many scene URLs into JSONL")
    batch.add_argument("input", help="Text file with one URL per line")
    batch.add_argument("--out", help="Output JSONL file (default: stdout)")
    batch.set_defaults(func=_cmd_batch)

    return parser


_default_site: Optional[str] = None
_default_package_dir: Optional[str] = None


def main_for(site: str, argv: Optional[List[str]] = None,
             package_dir: Optional[os.PathLike] = None) -> int:
    """Run the shared CLI for one site package.

    The thin ``<site>_scraper.py`` entry points call this with their own site
    key and package directory, so ``--site`` and ``--index`` work even when the
    YAML does not pass them.
    """
    global _default_site, _default_package_dir
    if site not in SITES:
        raise SystemExit(f"unknown KVS site: {site!r}")
    _default_site = site
    _default_package_dir = str(package_dir) if package_dir else None
    return main(argv)


def main(argv: Optional[List[str]] = None) -> int:
    _index_result = run_index_cli(argv, __file__, package_dir=_default_package_dir)
    if _index_result is not None:
        return _index_result
    global _proxy_override  # noqa: PLW0603 - simple module-level option
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.site is None and _default_site:
        args.site = _default_site
    _proxy_override = args.proxy

    try:
        if args.stash:
            payload = json.load(sys.stdin)
            if not isinstance(payload, dict):
                raise ScraperError("Stash input must be a JSON object")
            if args.site and not payload.get("site"):
                payload["site"] = args.site
            search_action = args.stash.endswith("ByName")
            try:
                result = stash_action(args.stash, payload)
            except Exception as exc:  # keep Stash batches alive on scraper failures
                print(f"error: {exc}", file=sys.stderr)
                result = [] if search_action else {}
            if result is None:
                result = [] if search_action else {}
            print(json.dumps(_stash_result(result), ensure_ascii=False))
            return 0

        if not getattr(args, "func", None):
            parser.print_help()
            return 2

        return args.func(args)
    except ScraperError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"error: invalid JSON input: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:  # e.g. piped into head
        return 0


def _stash_result(value):
    """Recursively rename the deprecated Stash ``url`` key to ``urls``."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "url":
                if "urls" not in value and item not in (None, "", [], {}):
                    result["urls"] = [item] if isinstance(item, str) else item
                continue
            if key == "tags" and isinstance(item, list):
                result[key] = _normalise_tag_list(item)
                continue
            result[key] = _stash_result(item)
        return result
    if isinstance(value, list):
        return [_stash_result(item) for item in value]
    return value


if __name__ == "__main__":
    sys.exit(main())

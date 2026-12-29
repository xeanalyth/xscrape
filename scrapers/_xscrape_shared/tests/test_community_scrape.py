# SPDX-License-Identifier: AGPL-3.0-or-later
"""Offline tests for the shared adopted-community XPath/JSON runtime."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from xscrape_common import community_scrape as cs  # noqa: E402
from xscrape_common.web import parse_html  # noqa: E402


def _xpath_tree(markup: str):
    return parse_html(markup)


def test_xpath_variables_postprocess_and_nested_objects():
    markup = """
    <html><body>
      <div class="scene">
        <h1>Scene &amp; Title</h1>
        <p>First paragraph</p>
        <p>Second paragraph</p>
        <dl class="profile">
          <dt>Height</dt><dd>170 cm</dd>
          <dt>Hair</dt><dd>Brown</dd>
        </dl>
        <span class="tag">#One</span>
        <span class="tag">#Two</span>
        <script>video_models: 'Alice, Bob'</script>
        <link rel="canonical" href="/video/12/scene-title">
        <a class="studio" href="/studio/7">Site X</a>
      </div>
    </body></html>
    """
    spec = {
        "name": "Example",
        "actions": {
            "sceneByURL": [{
                "action": "scrapeXPath",
                "url": ["example.test/video/"],
                "scraper": "sceneScraper",
            }],
        },
        "xPathScrapers": {
            "sceneScraper": {
                "common": {
                    "$scene": "//div[@class='scene']",
                    "$profile": "$scene//dl[@class='profile']/dt",
                },
                "scene": {
                    "Title": "$scene/h1",
                    "Details": {
                        "selector": "$scene/h1 | $scene/p",
                        "concat": " | ",
                    },
                    "Date": {
                        "fixed": "Jan 02, 2006",
                        "postProcess": [{"parseDate": "Jan 02, 2006"}],
                    },
                    "Performers": {
                        "Name": {
                            "selector": "//script/text()",
                            "postProcess": [{
                                "replace": [{
                                    "regex": r".*video_models:\s*'([^']*)'.*",
                                    "with": "$1",
                                }],
                            }],
                            "split": ", ",
                        },
                        "URLs": {
                            "selector": "//script/text()",
                            "postProcess": [{
                                "replace": [{
                                    "regex": r".*",
                                    "with": "https://example.test/p/",
                                }],
                            }],
                            "split": "\n",
                        },
                    },
                    "Tags": {
                        "Name": {
                            "selector": "$scene/span[@class='tag']",
                            "postProcess": [{
                                "replace": [{"regex": r"^#", "with": ""}],
                            }],
                        },
                    },
                    "Studio": {
                        "Name": "$scene/a[@class='studio']",
                        "URLs": "$scene/a[@class='studio']/@href",
                    },
                    "URLs": {
                        "selector": "//link[@rel='canonical']/@href",
                        "postProcess": [{"replace": [{
                            "regex": "^/",
                            "with": "https://example.test/",
                        }]}],
                    },
                },
            },
        },
        "jsonScrapers": {},
        "driver": {},
    }
    document = _xpath_tree(markup)
    context = {
        "spec": spec,
        "site": "example",
        "proxy": None,
        "mode": "xpath",
        "common": spec["xPathScrapers"]["sceneScraper"]["common"],
        "query_url": "https://example.test/video/12/scene-title",
        "source_url": "https://example.test/video/12/scene-title",
        "payload": {"url": "https://example.test/video/12/scene-title"},
        "cache": {"https://example.test/video/12/scene-title": document},
    }
    result = cs._map_kind_fields(
        "scene", spec["xPathScrapers"]["sceneScraper"], document, context)

    assert result["title"] == "Scene & Title"
    assert result["details"] == (
        "Scene & Title | First paragraph | Second paragraph")
    assert result["date"] == "2006-01-02"
    assert [item["name"] for item in result["performers"]] == ["Alice", "Bob"]
    assert [item["name"] for item in result["tags"]] == ["One", "Two"]
    assert result["studio"] == {
        "name": "Site X",
        "urls": ["https://example.test/studio/7"],
    }
    assert result["urls"] == ["https://example.test/video/12/scene-title"]


def test_json_paths_filter_flatten_and_literal_selector():
    payload = [{
        "title": {"rendered": "Post Title"},
        "link": "https://example.test/post",
        "_embedded": {
            "wp:term": [[
                {"taxonomy": "category", "name": "Ignored"},
                {"taxonomy": "post_tag", "name": "Blue"},
                {"taxonomy": "post_tag", "name": "Green"},
            ]],
        },
    }]
    assert cs._eval_json_path(payload, "0.title.rendered") == ["Post Title"]
    assert cs._eval_json_path(
        payload,
        '0._embedded.wp:term.@flatten.#(taxonomy=="post_tag")#.name',
    ) == ["Blue", "Green"]
    literal = cs._eval_json_path(
        {"entities": {"Q1": {"labels": {"en": {"value": "Name"}}}}},
        '{"en":entities.*.labels.en.value}',
    )
    assert json.loads(literal[0]) == {"en": "Name"}


def test_javascript_postprocess_variants():
    assert cs._apply_javascript(
        "const { en, mul } = JSON.parse(value); return en || mul || \"\";",
        '{"en":"","mul":"Fallback"}',
    ) == "Fallback"
    assert cs._apply_javascript(
        "const m = /(Uncut|Cut)/.exec(value); return m ? m[1] : \"\";",
        "Cut cock",
    ) == "Cut"
    assert cs._apply_javascript(
        "const years = value.match(/\\d{4}/g) || [];\nreturn years.length > 1 ? years[years.length - 1] : \"\";",
        "2010 - 2018",
    ) == "2018"
    urls = cs._apply_javascript(
        "const { insta, tw } = JSON.parse(value); const list = (v) => (Array.isArray(v) ? v : v ? [v] : []); return [...list(insta).map((h) => `https://www.instagram.com/${h}`), ...list(tw).map((h) => `https://twitter.com/${h}`)].join(\"\\n\");",
        '{"insta":["a"],"tw":"b"}',
    )
    assert urls.splitlines() == [
        "https://www.instagram.com/a",
        "https://twitter.com/b",
    ]


def test_subscraper_fetches_related_json_and_applies_postprocess(monkeypatch):
    fetched = {
        "https://example.test/wiki/Q1": {"name": "Ada", "hair": "1"},
        "https://example.test/api/Q1.json": {
            "entities": {"Q1": {"labels": {"en": {"value": "Brown"}}}}
        },
    }
    monkeypatch.setattr(
        cs, "_fetch_document", lambda url, context: fetched[url])
    spec = {
        "name": "Example",
        "actions": {"performerByURL": [{
            "action": "scrapeJson",
            "url": ["example.test/wiki/Q"],
            "queryURL": "{url}",
            "scraper": "performerScraper",
        }]},
        "xPathScrapers": {},
        "jsonScrapers": {
            "performerScraper": {
                "performer": {
                    "Name": "name",
                    "HairColor": {
                        "selector": "hair",
                        "postProcess": [
                            {"replace": [
                                {"regex": "^", "with": "https://example.test/api/Q"},
                                {"regex": "$", "with": ".json"},
                            ]},
                            {"subScraper": {
                                "selector": "entities.*.labels.en.value",
                            }},
                        ],
                    },
                },
            },
        },
        "driver": {},
    }
    result = cs.run_action(
        spec, "performerByURL",
        {"url": "https://example.test/wiki/Q1"}, site="example")
    assert result["name"] == "Ada"
    assert result["hair_color"] == "Brown"


def test_action_matching_query_replace_and_search_results(monkeypatch):
    markup = """
    <div id="items">
      <a class="item" title="First Result"
         href="https://example.test/videos/1/first">
         <span class="thumb"><img data-src="//img.test/1.jpg"></span></a>
      <a class="item" title="Second Result"
         href="https://example.test/videos/2/second">
         <span class="thumb"><img data-src="//img.test/2.jpg"></span></a>
    </div>
    """
    document = _xpath_tree(markup)
    seen = {}

    def fake_fetch(url, context):
        seen["url"] = url
        return document

    monkeypatch.setattr(cs, "_fetch_document", fake_fetch)
    spec = {
        "name": "Example",
        "actions": {
            "sceneByName": {
                "action": "scrapeXPath",
                "queryURL": "https://example.test/search?q={}",
                "scraper": "search",
            },
            "sceneByURL": [{
                "action": "scrapeXPath",
                "url": ["example.test/videos/"],
                "queryURL": "{url}",
                "queryURLReplace": {"url": [{
                    "regex": r"\?lang=\w+", "with": "",
                }]},
                "scraper": "scene",
            }],
        },
        "xPathScrapers": {
            "search": {
                "common": {"$item": "//a[@class='item']"},
                "scene": {
                    "Title": "$item/@title",
                    "URLs": "$item/@href",
                    "Image": {
                        "selector": "$item//img/@data-src",
                        "postProcess": [{
                            "replace": [{"regex": "^", "with": "https:"}],
                        }],
                    },
                },
            },
            "scene": {
                "scene": {"Title": "//h1"},
            },
        },
        "jsonScrapers": {},
        "driver": {},
    }
    results = cs.run_action(
        spec, "sceneByName", {"name": "First Result"}, site="example")
    assert seen["url"] == "https://example.test/search?q=First+Result"
    assert results == [
        {"title": "First Result",
         "urls": ["https://example.test/videos/1/first"],
         "image": "https://img.test/1.jpg"},
        {"title": "Second Result",
         "urls": ["https://example.test/videos/2/second"],
         "image": "https://img.test/2.jpg"},
    ]
    assert cs._query_url(
        spec["actions"]["sceneByURL"][0],
        "https://example.test/videos/1/first?lang=en") == (
            "https://example.test/videos/1/first")


def test_pattern_matching_handles_scheme_subdomains_and_paths():
    assert cs._pattern_matches(
        "https://www.example.test/video/1/slug", "example.test/video/")
    assert cs._pattern_matches(
        "https://sub.example.test/video/1", ".example.test")
    assert not cs._pattern_matches(
        "https://example.test/photo/1", "example.test/video/")

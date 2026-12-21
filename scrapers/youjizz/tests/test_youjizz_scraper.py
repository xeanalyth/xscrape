import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import youjizz_scraper as yj  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"
SCENE_URL = (
    "https://www.youjizz.com/videos/"
    "double-anal-double-penetration-group-fuck-4-black-men-fuck-2-white-"
    "girls-40091561.html")
SCENE2_URL = "https://www.youjizz.com/videos/riley-reid-mage-65168042.html"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_scene_fields_parse():
    scene = yj.parse_scene(fixture("scene.html"), SCENE_URL)

    assert scene["title"].startswith("Double Anal Double Penetration")
    assert scene["date"] == "2014-01-01"
    assert scene["duration"] == 365
    assert scene["image"].startswith("https://cdne-pics.youjizz.com/")
    assert scene["urls"] == [SCENE_URL]


def test_scene_tags_are_normalised_and_deduplicated():
    scene = yj.parse_scene(fixture("scene.html"), SCENE_URL)

    names = [tag["name"] for tag in scene["tags"]]
    assert "Anal" in names
    assert "Double Penetration" in names
    assert len(names) == len(set(names))


def test_scene_tags_dedupe_case_insensitively():
    scene = yj.parse_scene(fixture("scene2.html"), SCENE2_URL)

    names = [tag["name"].casefold() for tag in scene["tags"]]
    assert names.count("teen") == 1
    assert names.count("blowjob") == 1


def test_scene_tags_split_camel_case_compounds():
    scene = yj.parse_scene(fixture("scene.html"), SCENE_URL)

    names = [tag["name"] for tag in scene["tags"]]
    assert "High Definition" in names
    assert "HighDefinition" not in names


def test_tags_split_compound_names_before_deduplicating():
    markup = (
        '<html><body><div class="tag-list"><ul>'
        '<li><a href="/tags/group-1.html">group</a></li>'
        '<li><a href="/tags/hardcore-1.html">hardcore</a></li>'
        '<li><a href="/tags/GroupSex-1.html">GroupSex</a></li>'
        '<li><a href="/tags/HighDefinition-1.html">HighDefinition</a></li>'
        '<li><a href="/tags/GroupSex-1.html">GroupSex</a></li>'
        '</ul></div></body></html>')

    names = [tag["name"] for tag in yj._tags(yj._document(markup))]

    assert names == ["Group", "Hardcore", "Group Sex", "High Definition"]


def test_search_results_keep_titles_not_quality_labels():
    results = yj._search_results(fixture("search.html"))

    assert results[0]["title"].startswith("Riley Reid cumshot compilation")
    assert all(result["title"].strip().upper() != "HD" for result in results)
    assert len({result["id"] for result in results}) == len(results)


def test_scene_fragment_uses_watch_url(monkeypatch):
    monkeypatch.setattr(yj, "fetch_page", lambda url: fixture("scene.html"))

    result = yj.scene_fragment({"urls": [SCENE_URL]})

    assert result["title"].startswith("Double Anal")
    assert result["urls"] == [SCENE_URL]


def test_embed_url_resolves_through_search(monkeypatch):
    results = (
        '<html><body><a class="video-title" href="/videos/'
        'lucy-everleigh-rough-and-intense-sex-tape-52267421.html">'
        'Lucy Everleigh Rough and Intense Sex Tape</a></body></html>')

    def fake_fetch(url):
        if "/embed/" in url:
            return fixture("embed.html")
        if "/search/" in url:
            return results
        return fixture("scene2.html")

    monkeypatch.setattr(yj, "fetch_page", fake_fetch)

    result = yj.scene_fragment(
        {"urls": ["https://www.youjizz.com/videos/embed/52267421"]})

    assert result["title"] == "Riley Reid Mage"
    assert result["urls"] == [SCENE2_URL]


def test_scene_fragment_searches_by_title(monkeypatch):
    monkeypatch.setattr(yj, "fetch_page", lambda url: (
        fixture("search.html") if "/search/" in url else fixture("scene2.html")))

    result = yj.scene_fragment({"title": "Riley Reid Mage"})

    assert result["title"] == "Riley Reid Mage"


def test_scene_search_returns_a_list(monkeypatch):
    monkeypatch.setattr(yj, "fetch_page", lambda url: (
        fixture("search.html") if "/search/" in url else fixture("scene2.html")))

    result = yj.stash_action("sceneByName", {"name": "Riley Reid Mage"})

    assert isinstance(result, list)
    assert result[0]["title"] == "Riley Reid Mage"


def test_stash_scene_miss_prints_empty_object(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"title": "zzzz nothing"}'))
    monkeypatch.setattr(yj, "fetch_page", lambda url: fixture("search.html"))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert yj._stash("sceneByQueryFragment") == 0

    assert out.getvalue().strip() == "{}"


def test_stash_search_miss_prints_empty_list(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO('{"name": "zzzz nothing"}'))
    monkeypatch.setattr(yj, "fetch_page", lambda url: fixture("search.html"))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert yj._stash("sceneByName") == 0

    assert out.getvalue().strip() == "[]"


def test_stash_scene_error_prints_empty_object(monkeypatch):
    monkeypatch.setattr(
        sys, "stdin", io.StringIO('{"url": "https://www.youjizz.com/videos/gone-1.html"}'))
    monkeypatch.setattr(
        yj, "stash_action",
        lambda action, payload: (_ for _ in ()).throw(yj.ScraperError("Not found")))
    out = io.StringIO()
    monkeypatch.setattr(sys, "stdout", out)

    assert yj._stash("sceneByURL") == 0

    assert out.getvalue().strip() == "{}"


def test_stash_result_renames_url_key():
    assert yj._stash_result({"url": "https://example.com/x"}) == {
        "urls": ["https://example.com/x"]}


def test_fetch_page_retries_transient_403(monkeypatch):
    calls = []

    def fake_page(url, proxy):
        calls.append(url)
        if len(calls) == 1:
            raise yj.ScraperError(
                f"HTTP 403 for {url}", status=403)
        return "ok"

    monkeypatch.setattr(yj, "_urllib_page", fake_page)
    monkeypatch.setattr(yj, "_curl_cffi_requests", None)
    monkeypatch.setattr(yj.time, "sleep", lambda seconds: None)

    assert yj.fetch_page("https://www.youjizz.com/search/x-1.html") == "ok"
    assert len(calls) == 2


def test_fetch_page_falls_back_to_browser_impersonation(monkeypatch):
    monkeypatch.setattr(
        yj, "_urllib_page",
        lambda url, proxy: (_ for _ in ()).throw(
            yj.ScraperError(f"HTTP 403 for {url}", status=403)))
    monkeypatch.setattr(
        yj, "_curl_cffi_page", lambda url, proxy: "impersonated")
    monkeypatch.setattr(yj, "_curl_cffi_requests", object())

    assert yj.fetch_page(
        "https://www.youjizz.com/search/x-1.html") == "impersonated"


def test_fetch_page_does_not_retry_404(monkeypatch):
    calls = []

    def fake_page(url, proxy):
        calls.append(url)
        raise yj.ScraperError(f"Not found: {url}", status=404)

    monkeypatch.setattr(yj, "_urllib_page", fake_page)
    monkeypatch.setattr(yj, "_curl_cffi_requests", None)
    monkeypatch.setattr(yj.time, "sleep", lambda seconds: None)

    try:
        yj.fetch_page("https://www.youjizz.com/videos/gone-1.html")
    except yj.ScraperError as exc:
        assert exc.status == 404
    else:
        raise AssertionError("expected ScraperError")
    assert len(calls) == 1

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "xscrape_index", ROOT / "xscrape_common" / "index.py")
index = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(index)


def test_extract_index_entries_returns_urls_and_titles():
    markup = """
    <html><body>
      <a href="/video/123/first-scene/">First Scene</a>
      <a href="/video/456/second-scene/"><span>Second</span> Scene</a>
      <a href="/video/456/second-scene/">Duplicate</a>
      <a href="/video/789/no-title/"><img alt="Image Title" src="x.jpg"></a>
      <a href="/video/999/title-attribute/" title="Attribute Title">ignored</a>
      <a href="/login">Login</a>
      <a href="/video/111/cover.jpg">Cover</a>
      <a href="/?page=2">Next</a>
      <a href="javascript:void(0)">Menu</a>
    </body></html>
    """
    entries = index.extract_index_entries(
        markup, "https://example.com/", ["example.com/video/"])
    assert entries == [
        {"url": "https://example.com/video/123/first-scene/",
         "title": "First Scene"},
        {"url": "https://example.com/video/456/second-scene/",
         "title": "Second Scene"},
        {"url": "https://example.com/video/789/no-title/",
         "title": "Image Title"},
        {"url": "https://example.com/video/999/title-attribute/",
         "title": "Attribute Title"},
    ]


def test_extract_index_entries_honours_limit_and_relative_base():
    markup = '<a href="123/scene/">Scene</a><a href="456/other/">Other</a>'
    entries = index.extract_index_entries(
        markup, "https://example.com/videos/", ["example.com/videos/"],
        limit=1)
    assert entries == [
        {"url": "https://example.com/videos/123/scene/", "title": "Scene"}]

    entries = index.extract_index_entries(
        markup, "https://example.com/videos/", ["example.com/videos/"])
    assert [entry["url"] for entry in entries] == [
        "https://example.com/videos/123/scene/",
        "https://example.com/videos/456/other/",
    ]


def test_card_badges_do_not_become_titles():
    markup = """
    <a href="/video/1/duration-card/"><span>29:06</span> Real Scene Title</a>
    <a href="/video/2/resolution-card/">1080p</a>
    <a href="/video/3/title-attribute/" title="Attribute Scene Title">1080p</a>
    <a href="/video/4/alt-card/"><img alt="Alt Scene Title"></a>
    <a href="/video/5/no-title-here/">06:12</a>
    """
    entries = index.extract_index_entries(
        markup, "https://example.com/", ["example.com/video/"])
    titles = {entry["url"].rsplit("/", 2)[-2]: entry["title"]
              for entry in entries}
    assert titles == {
        "duration-card": "Real Scene Title",
        "resolution-card": "Resolution card",
        "title-attribute": "Attribute Scene Title",
        "alt-card": "Alt Scene Title",
        "no-title-here": "No title here",
    }


def test_package_patterns_reads_yaml_and_manifest(tmp_path):
    package = tmp_path / "site"
    package.mkdir()
    (package / "site.yml").write_text("""
sceneByURL:
  - action: script
    url:
      - example.com/videos/
    script:
      - python3
      - site_scraper.py
      - --stash
      - sceneByURL
performerByURL:
  - action: script
    url:
      - example.com/models/
    script:
      - python3
      - site_scraper.py
      - --stash
      - performerByURL
""")
    (package / "manifest").write_text("""
id: site
name: Site
metadata:
  scene_urls:
  - example.com/videos/
  group_urls:
  - example.com/groups/
""")
    assert index.package_patterns(package, "scene") == {
        "scene": ["example.com/videos/"]}
    assert index.package_patterns(package, "auto") == {
        "scene": ["example.com/videos/"]}
    assert index.package_patterns(package, "all") == {
        "all": [
            "example.com/videos/",
            "example.com/models/",
            "example.com/groups/",
        ]}
    assert index.package_patterns(package, "group") == {
        "group": ["example.com/groups/"]}


def test_site_hint_narrows_multi_site_packages(tmp_path):
    package = tmp_path / "kvs"
    package.mkdir()
    for site, host in (("first", "first.example"), ("second", "second.example")):
        (package / f"{site}.yml").write_text(f"""
sceneByURL:
  - action: script
    url:
      - {host}/videos/
    script:
      - python3
      - kvs_scraper.py
      - --stash
      - sceneByURL
      - --site
      - {site}
""")
    (package / "manifest").write_text("""
id: kvs
name: KVS
metadata:
  scene_urls:
  - first.example/videos/
  - second.example/videos/
""")
    patterns = index.package_patterns(package, "scene", "second")
    assert patterns == {"scene": ["second.example/videos/"]}
    assert index.default_index_url(
        patterns["scene"], package / "kvs_scraper.py") == (
            "https://second.example/")


def test_manifest_index_url_and_index_urls_override_scene_patterns(tmp_path):
    package = tmp_path / "site"
    package.mkdir()
    (package / "manifest").write_text("""
id: site
name: Site
metadata:
  index_url: https://example.com/new
  index_urls:
  - example.com/videos/
  scene_urls:
  - example.com
""")
    assert index.manifest_index_url(package) == "https://example.com/new"
    assert index.package_patterns(package, "scene") == {
        "scene": ["example.com/videos/"]}
    assert index.package_patterns(package, "performer") == {}


def test_run_index_cli_uses_entries_provider(tmp_path, monkeypatch, capsys):
    package = tmp_path / "site"
    package.mkdir()
    script = package / "site_scraper.py"
    script.write_text("")
    (package / "manifest").write_text("""
id: site
name: Site
metadata:
  index_url: https://example.com/api/latest
  scene_urls:
  - example.com/videos/
""")
    called = {}

    def provider(url, timeout, limit, kind):
        called.update(url=url, timeout=timeout, limit=limit, kind=kind)
        return [{"url": "https://example.com/videos/1/", "title": "One"}]

    monkeypatch.setattr(
        index, "fetch_index_html",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("fetch")))
    assert index.run_index_cli(
        ["--index", "--index-limit", "2"], script,
        entries_provider=provider) == 0
    assert called == {
        "url": "https://example.com/api/latest",
        "timeout": 20.0,
        "limit": 2,
        "kind": "scene",
    }
    assert json.loads(capsys.readouterr().out) == [
        {"url": "https://example.com/videos/1/", "title": "One"}]


def test_manifest_patterns_work_without_pyyaml(tmp_path, monkeypatch):
    package = tmp_path / "site"
    package.mkdir()
    (package / "manifest").write_text("""
id: site
name: Site
metadata:
  scene_urls:
  - example.com/videos/
  performer_urls:
  - example.com/models/
version: "20260101.000000"
""")
    monkeypatch.setattr(index, "_yaml_module", lambda: None)
    assert index._manifest_patterns(package) == {
        "scene": ["example.com/videos/"],
        "performer": ["example.com/models/"],
    }


def test_default_index_url_uses_script_base_then_pattern_host(tmp_path):
    script = tmp_path / "site_scraper.py"
    script.write_text('BASE = "https://www.example.com"\n')
    assert index.default_index_url(
        ["example.org/videos/"], script) == "https://www.example.com/"
    assert index.default_index_url(
        ["example.org/videos/", "mirror.example.org/videos/"]) == (
            "https://example.org/")


def test_run_index_cli_prints_json_and_uses_inferred_url(
        tmp_path, monkeypatch, capsys):
    package = tmp_path / "site"
    package.mkdir()
    script = package / "site_scraper.py"
    script.write_text('BASE = "https://www.example.com"\n')
    (package / "manifest").write_text("""
id: site
name: Site
metadata:
  scene_urls:
  - example.com/videos/
""")
    seen = {}

    def fake_fetch(url, timeout=20.0):
        seen["url"] = url
        return '<a href="/videos/1/scene/">Scene One</a>'

    monkeypatch.setattr(index, "fetch_index_html", fake_fetch)
    assert index.run_index_cli(["--index"], script) == 0
    assert seen["url"] == "https://www.example.com/"
    assert json.loads(capsys.readouterr().out) == [
        {"url": "https://www.example.com/videos/1/scene/",
         "title": "Scene One"}]


def test_run_index_cli_returns_none_without_the_option(tmp_path):
    script = tmp_path / "site_scraper.py"
    script.write_text("")
    assert index.run_index_cli(["scene", "https://example.com/"], script) is None


def test_run_index_cli_explicit_url_and_jsonl(tmp_path, monkeypatch, capsys):
    package = tmp_path / "site"
    package.mkdir()
    script = package / "site_scraper.py"
    script.write_text("")
    (package / "manifest").write_text("""
id: site
name: Site
metadata:
  scene_urls:
  - example.com/videos/
""")
    monkeypatch.setattr(
        index, "fetch_index_html",
        lambda url, timeout=20.0: '<a href="/videos/2/other/">Other</a>')
    assert index.run_index_cli(
        ["--index", "https://www.example.com/list/", "--index-jsonl"],
        script) == 0
    assert json.loads(capsys.readouterr().out) == {
        "url": "https://www.example.com/videos/2/other/",
        "title": "Other",
    }

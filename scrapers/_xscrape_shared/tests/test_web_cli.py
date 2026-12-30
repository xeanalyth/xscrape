import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from xscrape_common import cli, web


def test_clean_text_and_absolute_url():
    assert web.clean_text("  <b>Hello</b> &amp; world  ") == "Hello & world"
    assert web.absolute_url("https://example.com/a/b",
                            "../c.jpg") == "https://example.com/c.jpg"
    assert web.normalise_proxy("socks5://proxy:1080") == "socks5h://proxy:1080"


def test_parse_html_helpers():
    tree = web.parse_html(
        '<html><body><h1 class="title">Title</h1><a href="/x">One</a>'
        '<a href="/y">Two</a></body></html>')
    assert web.first_text(tree, ["//h1"]) == "Title"
    assert web.first_attr(tree, ["//a[1]/@href"]) == "/x"
    assert web.all_texts(tree, ["//a"]) == ["One", "Two"]


def test_stash_cli_dispatch_search_and_detail(capsys, monkeypatch):
    def handler(payload):
        return {"title": payload["name"]} if payload.get("name") else {}
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO('{"name":"X"}'))
    assert cli.run_stash_cli({"sceneByName": handler}, script_file="x.py",
                             argv=["--stash", "sceneByName"]) == 0
    assert capsys.readouterr().out.strip() == '{"title": "X"}'


def test_looks_like_age_gate():
    assert web.looks_like_age_gate(
        '<button id="ageConfirmationButton">Yes, I am 18+</button>')
    assert web.looks_like_age_gate("<h1>Confirm You are Over 18.</h1>")
    assert not web.looks_like_age_gate("<h1>Scene title</h1>")

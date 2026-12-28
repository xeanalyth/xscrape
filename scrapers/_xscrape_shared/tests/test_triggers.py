import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "xscrape_triggers", ROOT / "xscrape_common" / "triggers.py")
triggers = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(triggers)


def test_normalise_trigger_words_trims_and_dedupes():
    assert triggers.normalise_trigger_words(
        ["  BiGuysFuck ", "biguysfuck", "", "Bi   Guys Fuck", None]
    ) == ["BiGuysFuck", "Bi Guys Fuck"]


def test_run_trigger_words_cli_prints_json(capsys):
    result = triggers.run_trigger_words_cli(
        ["--trigger-words"], lambda: ["Example", " example ", "Example Site"])
    assert result == 0
    assert capsys.readouterr().out == '["Example", "Example Site"]\n'


def test_run_trigger_words_cli_returns_none_without_option():
    assert triggers.run_trigger_words_cli(
        ["--stash", "sceneByURL"], lambda: ["Example"]) is None


def test_run_trigger_words_cli_reports_provider_errors(capsys):
    def fail():
        raise RuntimeError("boom")

    assert triggers.run_trigger_words_cli(["--trigger-words"], fail) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "boom" in captured.err

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "builder"))

import local_env  # noqa: E402


def test_parse_env_ignores_comments_and_blank_lines():
    values = local_env.parse_env(
        "# comment\nexport A=1\n\nB = \"two\"\nno_separator\n")

    assert values == {"A": "1", "B": "two"}


def test_load_local_env_sets_only_missing_values(monkeypatch, tmp_path):
    source = tmp_path / "env"
    source.write_text("KEEP=from-file\nFILL=from-file\n", encoding="utf-8")
    monkeypatch.setenv("KEEP", "from-environment")
    monkeypatch.delenv("FILL", raising=False)

    values = local_env.load_local_env(source)

    assert values == {"KEEP": "from-file", "FILL": "from-file"}
    assert local_env.get("KEEP") == "from-environment"
    assert local_env.get("FILL") == "from-file"


def test_load_local_env_without_file_is_a_no_op(tmp_path):
    assert local_env.load_local_env(tmp_path / "missing") == {}

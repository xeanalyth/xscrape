import datetime
import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).parents[1]
MANIFEST = (ROOT / "manifest").read_text(encoding="utf-8")


def _field(name):
    match = re.search(rf"(?m)^{re.escape(name)}:\s*(.+?)\s*$", MANIFEST)
    return match.group(1).strip().strip('"') if match else None


def _files():
    section = MANIFEST.split("files:", 1)[1]
    return re.findall(r"^-\s+(.+?)\s*$", section, re.M)


def test_files_exist():
    files = _files()
    assert files == ["heavyfetish.yml", "heavyfetish_scraper.py"]
    for name in files:
        assert (ROOT / name).is_file(), name


def test_content_hash_matches_listed_files():
    data = b"".join((ROOT / name).read_bytes() for name in _files())
    expected = hashlib.sha256(data).hexdigest()
    assert _field("content_hash") == expected


def test_version_matches_date():
    value = _field("version")
    parsed = datetime.datetime.strptime(
        _field("date"), "%Y-%m-%d %H:%M:%S")
    assert value == parsed.strftime("%Y%m%d.%H%M%S")


def test_date_is_valid_and_not_future():
    value = _field("date")
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", value)
    parsed = datetime.datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    assert parsed <= now + datetime.timedelta(minutes=5)


def test_manifest_identity_and_metadata():
    assert _field("id") == "heavyfetish"
    assert _field("name") == "HeavyFetish (XS)"
    assert "heavyfetish.com/fetish-models/" in MANIFEST
    assert "heavyfetish.com/videos/" in MANIFEST
    assert "heavyfetish.com/embed/" in MANIFEST


def test_all_stash_actions_are_declared():
    yml = (ROOT / "heavyfetish.yml").read_text(encoding="utf-8")
    for action in (
        "sceneByURL",
        "sceneByName",
        "sceneByQueryFragment",
        "sceneByFragment",
        "performerByURL",
        "performerByName",
        "performerByFragment",
    ):
        assert re.search(rf"(?m)^{action}:", yml), action
        assert f"- --stash\n      - {action}" in yml or (
            f"- --stash\n    - {action}" in yml
        ), action

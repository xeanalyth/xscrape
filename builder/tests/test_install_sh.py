"""End-to-end checks for the unified installer's local mode."""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "install.sh"


def run(*args, env=None):
    return subprocess.run(
        [str(INSTALLER), *args],
        capture_output=True, text=True, check=False,
        env={**os.environ, **(env or {})},
    )


def test_no_arguments_prints_usage_and_fails():
    result = run()

    assert result.returncode == 2
    assert "--stash-local PATH" in result.stderr
    assert "--stash-container NAME" in result.stderr


def test_list_shows_extractor_coverage_without_a_target():
    result = run("--list")

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[0].split() == ["PACKAGE", "EXTRACTOR"]
    assert any(line.split() == ["pornhub", "yes"] for line in lines[1:])
    assert any(line.split() == ["adultfilmindex", "-"] for line in lines[1:])
    assert "with yt-dlp extractors" in result.stdout


def test_help_succeeds():
    result = run("--help")

    assert result.returncode == 0
    assert "--scrapers LIST" in result.stdout


def test_local_install_copies_selected_package_and_families(tmp_path):
    result = run(
        "--stash-local", str(tmp_path),
        "--scrapers", "pornhub",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    installed = tmp_path / "scrapers" / "xscrape"
    # Directories use the manifest id so Stash's package manager can address
    # them; the YAML filename still determines the scraper id.
    assert (installed / "pornhub" / "pornhub.yml").is_file()
    assert (installed / "pornhub" / "pornhub_scraper.py").is_file()
    assert (installed / "pornhub" / "manifest").is_file()
    assert (installed / "_xscrape_shared" / "xscrape_common").is_dir()
    assert (installed / "_xscrape_aylo" / "xscrape_aylo.py").is_file()
    # Nothing outside the selection is installed.
    assert not (installed / "kvs").exists()
    assert (installed / "pornhub" / "README.md").is_file()
    assert not (tmp_path / "plugins").exists()


def test_local_install_replaces_stale_yaml_variant(tmp_path):
    package = tmp_path / "scrapers" / "xscrape" / "pornhub"
    package.mkdir(parents=True)
    (package / "pornhub-script.yml").write_text("old: true\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "pornhub",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    assert not (package / "pornhub-script.yml").exists()
    assert (package / "pornhub.yml").is_file()


def test_local_install_removes_legacy_uppercase_directory(tmp_path):
    legacy = tmp_path / "scrapers" / "xscrape" / "Pornhub"
    legacy.mkdir(parents=True)
    (legacy / "stale.yml").write_text("old: true\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "pornhub",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    assert not legacy.exists()
    assert (tmp_path / "scrapers" / "xscrape" / "pornhub" / "pornhub.yml").is_file()


def test_local_install_removes_renamed_id_directory(tmp_path):
    # yousex was previously installed under the CamelCase id YouSexMe, which
    # is not a case variant of the new lowercase id.
    legacy = tmp_path / "scrapers" / "xscrape" / "YouSexMe"
    legacy.mkdir(parents=True)
    (legacy / "yousex.yml").write_text("name: old\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "yousex",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    assert not legacy.exists()
    assert (tmp_path / "scrapers" / "xscrape" / "yousex" / "yousex.yml").is_file()


def test_local_install_disables_superseded_community_scraper(tmp_path):
    community = tmp_path / "scrapers" / "community" / "FreeonesCommunity"
    community.mkdir(parents=True)
    (community / "FreeonesCommunity.yml").write_text(
        "name: FreeonesCommunity\n", encoding="utf-8")
    (community / "manifest").write_text(
        "id: FreeonesCommunity\nname: FreeonesCommunity\n", encoding="utf-8")
    unrelated = tmp_path / "scrapers" / "community" / "Unrelated"
    unrelated.mkdir(parents=True)
    (unrelated / "Unrelated.yml").write_text(
        "name: Unrelated\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "freeones",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    assert not community.exists()
    assert (tmp_path / "scrapers-disabled" / "community" /
            "FreeonesCommunity" / "FreeonesCommunity.yml").is_file()
    assert unrelated.is_dir()
    assert (tmp_path / "scrapers" / "xscrape" / "freeones" /
            "manifest").is_file()


def test_local_install_disables_superseded_xscrape_package(tmp_path):
    old = tmp_path / "scrapers" / "xscrape" / "hotguysfuck"
    old.mkdir(parents=True)
    (old / "hotguysfuck.yml").write_text(
        "name: old\n", encoding="utf-8")
    (old / "manifest").write_text(
        "id: hotguysfuck\nname: \"HotGuysFuck (XS)\"\n", encoding="utf-8")
    keep = tmp_path / "scrapers" / "xscrape" / "pornhub"
    keep.mkdir(parents=True)
    (keep / "pornhub.yml").write_text("name: keep\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "blurredmedia",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    assert not old.exists()
    assert (tmp_path / "scrapers-disabled" / "xscrape" / "hotguysfuck" /
            "manifest").is_file()
    assert keep.is_dir()
    assert (tmp_path / "scrapers" / "xscrape" / "blurredmedia" /
            "manifest").is_file()


def test_local_install_dry_run_reports_superseded_moves(tmp_path):
    community = tmp_path / "scrapers" / "community" / "Pornbox"
    community.mkdir(parents=True)
    (community / "Pornbox.yml").write_text("name: Pornbox\n", encoding="utf-8")

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "pornbox",
        "--no-ytdlp", "--no-reload", "--skip-deps", "--dry-run",
    )

    assert result.returncode == 0, result.stderr
    assert "would disable community scraper" in result.stdout
    assert community.is_dir()
    assert not (tmp_path / "scrapers-disabled").exists()


def test_unknown_package_fails_before_writing(tmp_path):
    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "not-a-site",
        "--no-ytdlp", "--no-reload", "--skip-deps",
    )

    assert result.returncode == 2
    assert "unknown scraper package" in result.stderr
    assert not (tmp_path / "scrapers").exists()


def test_extractor_install_into_explicit_directory(tmp_path):
    extractors = tmp_path / "ytdlp"

    result = run(
        "--stash-local", str(tmp_path), "--scrapers", "none",
        "--ytdlp-dir", str(extractors), "--no-reload", "--skip-deps",
    )

    assert result.returncode == 0, result.stderr
    bundle = extractors / "xscrape" / "yt_dlp_plugins"
    assert bundle.is_dir()
    assert any(bundle.rglob("*.py"))


def test_no_stash_installs_extractors_without_a_target(tmp_path):
    extractors = tmp_path / "ytdlp"

    result = run("--no-stash", "--ytdlp-dir", str(extractors), "--skip-deps")

    assert result.returncode == 0, result.stderr
    assert (extractors / "xscrape" / "yt_dlp_plugins").is_dir()
    assert not (tmp_path / "scrapers").exists()


def test_options_without_a_target_default_to_extractors_only(tmp_path):
    extractors = tmp_path / "ytdlp"

    result = run("--ytdlp-dir", str(extractors), "--skip-deps")

    assert result.returncode == 0, result.stderr
    assert (extractors / "xscrape" / "yt_dlp_plugins").is_dir()
    assert not (tmp_path / "scrapers").exists()


def test_no_stash_rejects_stash_target(tmp_path):
    result = run("--no-stash", "--stash-local", str(tmp_path))

    assert result.returncode == 1
    assert "cannot be combined with --stash-local" in result.stderr


def test_no_stash_requires_extractors():
    result = run("--no-stash", "--no-ytdlp")

    assert result.returncode == 1
    assert "do not combine with --no-ytdlp" in result.stderr


FAKE_DOCKER = r'''
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

root = Path(os.environ["FAKE_CONTAINER_ROOT"])
log = Path(os.environ["FAKE_DOCKER_LOG"])
args = sys.argv[1:]
with log.open("a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\n")


def container_path(value):
    if value.startswith("/"):
        return root / value.lstrip("/")
    return Path(value)


if not args:
    sys.exit(1)
command = args[0]
if command == "inspect":
    print("true")
    sys.exit(0)
if command == "cp":
    source = Path(args[1])
    if ":" not in args[2]:
        sys.exit(1)
    _, destination_text = args[2].split(":", 1)
    destination = container_path(destination_text)
    if source.is_dir():
        if destination.exists():
            destination = destination / source.name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination, copy_function=shutil.copy2)
    else:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    sys.exit(0)
if command == "exec":
    index = 1
    while index < len(args) and args[index].startswith("-"):
        if args[index] in ("-e", "--env"):
            index += 2
        else:
            index += 1
    index += 1  # container name
    translated = []
    for value in args[index:]:
        if (value.startswith("/root/.stash")
                or value.startswith("/tmp/xscrape-install")):
            translated.append(str(container_path(value)))
        else:
            translated.append(value)
    sys.exit(subprocess.call(translated))
sys.exit(2)
'''


def test_container_install_stages_all_packages_in_one_transfer(tmp_path):
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_docker = tmp_path / "fake_docker.py"
    fake_docker.write_text(FAKE_DOCKER, encoding="utf-8")
    wrapper = fake_bin / "docker"
    wrapper.write_text(
        f"#!/bin/sh\nexec {sys.executable!r} {str(fake_docker)!r} \"$@\"\n",
        encoding="utf-8",
    )
    wrapper.chmod(0o755)

    container_root = tmp_path / "container"
    installed = container_root / "root" / ".stash" / "scrapers" / "xscrape"
    legacy = installed / "Pornhub"
    legacy.mkdir(parents=True)
    (legacy / "stale.yml").write_text("old: true\n", encoding="utf-8")
    community = (
        container_root / "root" / ".stash" / "scrapers" / "community" /
        "FreeonesCommunity")
    community.mkdir(parents=True)
    (community / "FreeonesCommunity.yml").write_text(
        "name: FreeonesCommunity\n", encoding="utf-8")
    log = tmp_path / "docker.log"

    env = {
        "PATH": f"{fake_bin}:{os.environ.get('PATH', '')}",
        "FAKE_CONTAINER_ROOT": str(container_root),
        "FAKE_DOCKER_LOG": str(log),
    }
    result = run(
        "--stash-container", "stash", "--scrapers", "pornhub,freeones",
        "--no-ytdlp", "--no-reload", "--skip-deps", env=env,
    )

    assert result.returncode == 0, result.stderr
    assert (installed / "pornhub" / "pornhub.yml").is_file()
    assert (installed / "pornhub" / "pornhub_scraper.py").is_file()
    assert (installed / "_xscrape_shared" / "xscrape_common").is_dir()
    assert (installed / "freeones" / "freeones.yml").is_file()
    assert not legacy.exists()
    assert not community.exists()
    assert (
        container_root / "root" / ".stash" / "scrapers-disabled" /
        "community" / "FreeonesCommunity" / "FreeonesCommunity.yml").is_file()

    calls = [
        json.loads(line)
        for line in log.read_text(encoding="utf-8").splitlines()
    ]
    copies = [call for call in calls if call and call[0] == "cp"]
    execs = [call for call in calls if call and call[0] == "exec"]
    assert len(copies) == 1
    # Apply the payload and clean up the temporary directory; no per-package
    # docker mkdir/cp/exec calls.
    assert len(execs) == 2
    assert all("mkdir" not in " ".join(call) for call in execs)

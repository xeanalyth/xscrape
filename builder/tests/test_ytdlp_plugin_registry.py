"""Guards the yt-dlp plugin registry.

A single public ``*IE`` class with a missing or non-string ``_VALID_URL``
breaks URL matching for every unrelated extractor (the TNAFlix base-class
incident: ``TypeError: first argument must be string or compiled pattern``).
These tests import every plugin module the way yt-dlp's plugin loader does and
assert that each registered class is sane, then ask the real yt-dlp CLI to load
the merged plugin tree so import/registration failures fail in CI instead of
during a bulk scan.

The per-package live ``yt-dlp --simulate`` check already runs daily through
``builder/live_plugin_tests.py``; it is deliberately not repeated here because CI
runners have no route to these sites.
"""

import importlib.util
import inspect
import os
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PACKAGES = ROOT / "scrapers"
# Local reference directories that are not deployed.
SKIP_PACKAGES = {"disabled"}

info_extractor = pytest.importorskip("yt_dlp.extractor.common").InfoExtractor


def _plugin_files():
    for path in sorted(PACKAGES.glob("*/yt_dlp_plugins/extractor/*.py")):
        if path.parent.parent.parent.name in SKIP_PACKAGES:
            continue
        yield path


def _load(path):
    name = "xscrape_plugin_%s_%s" % (
        path.parent.parent.parent.name.replace("-", "_"), path.stem)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _registered_classes(module):
    """Mirror yt_dlp.plugins.get_regular_classes filtering."""
    exported = getattr(module, "__all__", None)
    for name, obj in inspect.getmembers(module, inspect.isclass):
        if not name.endswith("IE") or obj.__module__ != module.__name__:
            continue
        if name.startswith("_") or getattr(obj, "PLUGIN_NAME", None) is not None:
            continue
        if exported is not None and name not in exported:
            continue
        if not issubclass(obj, info_extractor):
            continue
        yield name, obj


def _is_pattern(value):
    return isinstance(value, str) or isinstance(value, re.Pattern)


def test_every_registered_class_has_a_usable_valid_url():
    problems = []
    for path in _plugin_files():
        module = _load(path)
        for name, cls in _registered_classes(module):
            value = getattr(cls, "_VALID_URL", None)
            if not _is_pattern(value):
                problems.append(f"{path}: {name}._VALID_URL={value!r}")
                continue
            if isinstance(value, str):
                try:
                    re.compile(value)
                except re.error as exc:
                    problems.append(f"{path}: {name}._VALID_URL does not compile: {exc}")
    assert not problems, "\n".join(problems)


def test_every_plugin_module_registers_an_extractor():
    problems = []
    for path in _plugin_files():
        # yt-dlp skips private modules (leading underscore); they are shared
        # helpers imported by extractor plugins, not extractors themselves.
        if path.stem.startswith("_"):
            continue
        module = _load(path)
        regular = list(_registered_classes(module))
        overrides = [
            name for name, obj in inspect.getmembers(module, inspect.isclass)
            if (obj.__module__ == module.__name__
                and name.endswith("IE")
                and not name.startswith("_")
                and getattr(obj, "PLUGIN_NAME", None) is not None)
        ]
        if not regular and not overrides:
            problems.append(str(path))
    assert not problems, (
        "plugin modules that register no extractor class: "
        + ", ".join(problems))


def test_plugin_module_filenames_are_unique():
    stems = [path.stem for path in _plugin_files()]
    duplicates = sorted({stem for stem in stems if stems.count(stem) > 1})
    assert not duplicates, (
        "plugin modules share a filename stem and would shadow each other "
        "when merged into one plugin tree: " + ", ".join(duplicates))


def _plugin_class_names(module):
    """Every class the plugin loader should pick up, regular or override."""
    names = {name for name, _ in _registered_classes(module)}
    names.update(
        name for name, obj in inspect.getmembers(module, inspect.isclass)
        if (obj.__module__ == module.__name__
            and name.endswith("IE")
            and not name.startswith("_")
            and getattr(obj, "PLUGIN_NAME", None) is not None))
    return names


def test_ytdlp_cli_loads_the_merged_plugin_tree(tmp_path):
    # yt-dlp searches <plugin-dir>/<package>/yt_dlp_plugins, so mirror the
    # installed merged layout with a single xscrape plugin package.
    plugin_dir = tmp_path / "plugins"
    extractor_dir = plugin_dir / "xscrape" / "yt_dlp_plugins" / "extractor"
    extractor_dir.mkdir(parents=True)
    expected = set()
    for path in _plugin_files():
        link = extractor_dir / path.name
        if not link.exists():
            link.symlink_to(path)
        expected.update(_plugin_class_names(_load(path)))

    # Loading an info JSON exercises CLI startup (and therefore plugin
    # registration) without any network access. On this yt-dlp release
    # --list-extractors runs before plugins are loaded, so it cannot be used.
    info_json = tmp_path / "info.json"
    info_json.write_text(
        '{"id": "x", "title": "x", "extractor": "generic",'
        ' "extractor_key": "Generic", "webpage_url": "https://example.invalid/x",'
        ' "url": "https://example.invalid/x"}', encoding="utf-8")
    env = dict(os.environ)
    # Keep the user plugin tree and config out of the run.
    env["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    env.pop("YTDLP_NO_PLUGINS", None)
    command = [
        sys.executable, "-m", "yt_dlp", "--ignore-config", "--verbose",
        "--plugin-dirs", str(plugin_dir), "--simulate",
        "--load-info-json", str(info_json),
    ]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=180, env=env)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        pytest.skip(f"yt-dlp CLI unavailable: {exc}")

    output = result.stderr + result.stdout
    assert "Error while importing module" not in output, output
    marker = "[debug] Extractor Plugins: "
    lines = [line for line in output.splitlines() if marker in line]
    assert lines, output
    registered = lines[-1].split(marker, 1)[1]

    missing = sorted(
        name for name in expected
        if name not in registered and f"({name})" not in registered)
    assert not missing, (
        "yt-dlp did not register these plugin extractors: "
        + ", ".join(missing))

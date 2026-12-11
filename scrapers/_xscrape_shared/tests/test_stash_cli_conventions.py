"""Guard the Stash script-scraper calling convention.

Stash runs a script scraper as ``<script args...>`` and passes the JSON
fragment on stdin. xscrape packages standardised on the explicit
``--stash <camelCaseOperation>`` form so every script advertises the same
interface. A YAML/CLI mismatch fails only at scrape time in Stash, so enforce
it here.
"""

from pathlib import Path

import pytest
import yaml

PACKAGES = Path(__file__).resolve().parents[2]

OPERATIONS = {
    "performerByURL",
    "performerByName",
    "performerByFragment",
    "movieByURL",
    "groupByURL",
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "galleryByURL",
    "galleryByFragment",
    "imageByURL",
    "imageByFragment",
}

# Local reference packages that are never installed or released.
SKIP = set()


def _packages():
    for manifest in sorted(PACKAGES.glob("*/manifest")):
        name = manifest.parent.name
        if name in SKIP or name.endswith("-legacy"):
            continue
        for yml in sorted(manifest.parent.glob("*.yml")):
            yield yml


def _script_actions(node, top_level):
    """Yield ``(top_level, script_args)`` for every script scraper block."""
    if isinstance(node, dict):
        action = node.get("action")
        script = node.get("script")
        if action == "script" and isinstance(script, list):
            yield top_level, [str(item) for item in script]
        for value in node.values():
            yield from _script_actions(value, top_level)
    elif isinstance(node, list):
        for item in node:
            yield from _script_actions(item, top_level)


def _stash_operation(script):
    """Return the operation following ``--stash``, or None if absent."""
    for index, argument in enumerate(script[:-1]):
        if argument == "--stash":
            return script[index + 1]
    return None


def _actions(node, top_level):
    """Yield ``(top_level, action)`` for every action block in *node*."""
    if isinstance(node, dict):
        action = node.get("action")
        if action is not None:
            yield top_level, action
        for value in node.values():
            yield from _actions(value, top_level)
    elif isinstance(node, list):
        for item in node:
            yield from _actions(item, top_level)


def test_every_scraper_action_is_a_script():
    """xscrape packages are script scrapers; no YAML XPath/JSON parsers."""
    problems = []
    for yml in _packages():
        data = yaml.safe_load(yml.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        for top_level, action in _actions(data, None):
            if action != "script":
                problems.append(
                    f"{yml.relative_to(PACKAGES)}: {top_level} uses "
                    f"'action: {action}', not a script scraper")
    assert not problems, "\n".join(problems)


def test_packages_do_not_ship_standalone_index_cli_wrappers():
    """Site scripts handle ``--index`` themselves; wrappers hide that."""
    wrappers = sorted(
        path.relative_to(PACKAGES) for path in PACKAGES.glob("*/index_cli.py"))
    assert not wrappers, (
        "index_cli.py wrappers are obsolete; call run_index_cli() from the "
        "package's script instead: " + ", ".join(str(path) for path in wrappers))


def test_script_scrapers_use_stash_camelcase_operations():
    problems = []
    for yml in _packages():
        data = yaml.safe_load(yml.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        for top_level, value in data.items():
            for _, script in _script_actions(value, top_level):
                operation = _stash_operation(script)
                if operation is None:
                    problems.append(
                        f"{yml.relative_to(PACKAGES)}: {top_level} does not invoke "
                        f"'--stash <operation>': {script}"
                    )
                elif operation not in OPERATIONS:
                    problems.append(
                        f"{yml.relative_to(PACKAGES)}: {top_level} invokes "
                        f"'--stash {operation}', not a supported operation"
                    )
    assert not problems, "\n".join(problems)


def test_scene_by_url_scripts_support_stash_scene_by_url():
    problems = []
    for yml in _packages():
        data = yaml.safe_load(yml.read_text(encoding="utf-8"))
        blocks = data.get("sceneByURL") if isinstance(data, dict) else None
        if blocks is None:
            continue
        for _, script in _script_actions(blocks, "sceneByURL"):
            if _stash_operation(script) != "sceneByURL":
                problems.append(
                    f"{yml.relative_to(PACKAGES)}: sceneByURL script does not "
                    f"invoke '--stash sceneByURL': {script}"
                )
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
def test_operation_names_are_camel_case(operation):
    assert operation[:1].islower()
    assert "-" not in operation

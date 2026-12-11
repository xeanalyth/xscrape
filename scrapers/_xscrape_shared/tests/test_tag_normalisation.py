"""Guard that installed Stash scrapers normalise tags through the common library.

Stash tag names drift between sites (casing, underscores, hyphens, duplicates).
Every script scraper that emits ``tags`` must send them through
``xscrape_common.tags.normalise_tag_list`` so imports stay consistent. Family
wrappers delegate to a shared module, so that module is checked instead.
"""

import ast
import re
from pathlib import Path

PACKAGES = Path(__file__).resolve().parents[2]


def _packages():
    for manifest in sorted(PACKAGES.glob("*/manifest")):
        name = manifest.parent.name
        if name.endswith("-legacy"):
            continue
        yield manifest.parent


def _module_names(tree):
    """Return names bound at module/function scope, names loaded and imports."""
    bound = set()
    used = set()
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imported.add(node.module.split(".")[0])
            for alias in node.names:
                bound.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imported.add((alias.asname or alias.name).split(".")[0])
                bound.add((alias.asname or alias.name).split(".")[0])
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    bound.add(target.id)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            used.add(node.id)
    return bound, used, imported


def _resolve_family(name):
    return PACKAGES / ("_" + name) / (name + ".py")


def _script_files():
    for package in _packages():
        yield from sorted(package.glob("*_scraper.py"))


def test_installed_scrapers_normalise_tags_with_common_library():
    problems = []
    for script in _script_files():
        source = script.read_text(encoding="utf-8")
        tree = ast.parse(source)
        bound, used, imported = _module_names(tree)
        produces_tags = bool(re.search(r"""["']tags["']""", source))
        families = sorted(
            name for name in imported
            if name.startswith("xscrape_") and name != "xscrape_common")

        if families:
            for family in families:
                module = _resolve_family(family)
                if not module.is_file():
                    problems.append(f"{script}: unclear family module {family!r}")
                    continue
                family_source = module.read_text(encoding="utf-8")
                family_bound, family_used, _ = _module_names(
                    ast.parse(family_source))
                if "normalise_tag_list" not in family_bound:
                    problems.append(
                        f"{module}: does not bind normalise_tag_list")
                elif "normalise_tag_list" not in family_used:
                    problems.append(
                        f"{module}: never calls normalise_tag_list")
                if "xscrape_common.tags" not in family_source:
                    problems.append(
                        f"{module}: does not import from xscrape_common.tags")
            continue

        if not produces_tags:
            continue

        local_defs = {
            node.name for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        if "_normalise_tag_list" in local_defs:
            problems.append(
                f"{script}: defines a local tag helper instead of importing "
                "normalise_tag_list from xscrape_common.tags")

        imports_common_tags = any(
            isinstance(node, ast.ImportFrom)
            and node.module == "xscrape_common.tags"
            and any(alias.name == "normalise_tag_list"
                    for alias in node.names)
            for node in ast.walk(tree)
        )
        if not imports_common_tags:
            problems.append(
                f"{script}: does not import normalise_tag_list from "
                "xscrape_common.tags")
        if "_xscrape_shared" not in source:
            problems.append(
                f"{script}: does not add the _xscrape_shared tree to sys.path")

        helper = next(
            (name for name in ("_normalise_tag_list", "normalise_tag_list")
             if name in bound),
            None,
        )
        if helper is None:
            problems.append(
                f"{script}: emits tags but does not bind a tag normaliser")
            continue
        if helper not in used:
            problems.append(
                f"{script}: defines {helper} but never calls it")

    assert not problems, "\n".join(problems)

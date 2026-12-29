#!/usr/bin/env python3
"""Validate an xscrape package against the repository conventions.

This is the pre-deployment gate for a new or adopted package. It checks the
manifest, script-only YAML actions, the ``--stash <camelCaseOperation>``
calling convention, README, tests, manifest metadata (category, preferred
phase and trigger words), yt-dlp status, ``builder/live_targets.toml``
coverage, family wiring and documentation reminders without touching the
network.

Usage::

    python3 builder/check_package.py realitykings
    python3 builder/check_package.py freeones botd
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a test/build dependency
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
VERSION_PATTERN = re.compile(r"^\d{8}\.\d{6}$")
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
VERSION_FORMAT = "%Y%m%d.%H%M%S"
CATEGORIES = ("studio", "network", "marketplace", "aggregator")
CATEGORY_PHASES = {
    "studio": 2, "network": 2, "marketplace": 3, "aggregator": 3,
}
OPERATIONS = {
    "performerByURL", "performerByName", "performerByFragment",
    "movieByURL", "groupByURL", "sceneByURL", "sceneByName",
    "sceneByFragment", "sceneByQueryFragment", "galleryByURL",
    "galleryByFragment", "imageByURL", "imageByFragment",
}
URL_ACTIONS = {
    "sceneByURL", "performerByURL", "groupByURL", "galleryByURL",
    "imageByURL", "movieByURL",
}
SINGLE_DEFINITION_ACTIONS = {
    "sceneByName", "sceneByFragment", "sceneByQueryFragment",
    "performerByName", "performerByFragment", "galleryByFragment",
    "imageByFragment",
}
TARGET_KEYS = (
    "scene_url", "performer_url", "group_url", "gallery_url", "image_url",
    "ytdlp_url",
)
SUPERSEDES_KEYS = ("xscrape", "community")


@dataclass
class Report:
    package: str
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)


def _manifest_text(directory: Path) -> str:
    return (directory / "manifest").read_text(encoding="utf-8")


def _manifest_field(text: str, field: str) -> str:
    match = re.search(rf"^{re.escape(field)}:\s*(.+?)\s*$", text, re.M)
    if not match:
        return ""
    return match.group(1).strip().strip("\"'")


def _manifest_names(text: str) -> str:
    match = re.search(r"^name:\s*(.+?)\s*$", text, re.M)
    return match.group(1).strip() if match else ""


def _manifest_files(text: str) -> List[str]:
    lines = text.splitlines()
    files: List[str] = []
    in_files = False
    for raw in lines:
        stripped = raw.strip()
        if not in_files:
            if stripped == "files:":
                in_files = True
            continue
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- "):
            value = stripped[2:].strip().strip("\"'")
            if value:
                files.append(value)
            continue
        break
    return files


def _manifest_yaml(text: str) -> Dict[str, Any]:
    if yaml is None:
        return {}
    try:
        data = yaml.load(text, Loader=yaml.BaseLoader)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _has_ytdlp_plugin(directory: Path) -> bool:
    root = directory / "yt_dlp_plugins"
    if not root.is_dir():
        return False
    return any(
        path.suffix == ".py" and "__pycache__" not in path.parts
        and path.is_file()
        for path in root.rglob("*")
    )


def _script_blocks(node: Any, top_level: Optional[str] = None
                   ) -> Iterable[Tuple[str, str, List[str]]]:
    if isinstance(node, dict):
        action = node.get("action")
        script = node.get("script")
        if top_level is not None and isinstance(script, list):
            yield top_level, str(action), [str(item) for item in script]
        for value in node.values():
            yield from _script_blocks(value, top_level)
    elif isinstance(node, list):
        for item in node:
            yield from _script_blocks(item, top_level)


def _stash_operation(script: Sequence[str]) -> Optional[str]:
    for index, argument in enumerate(script[:-1]):
        if argument == "--stash":
            return script[index + 1]
    return None


def _load_yaml(path: Path) -> Any:
    text = path.read_text(encoding="utf-8")
    if yaml is not None:
        return yaml.safe_load(text)
    return None


def _check_manifest(directory: Path, report: Report,
                    repo_root: Path) -> Tuple[Dict[str, Any], List[str]]:
    manifest = directory / "manifest"
    if not manifest.is_file():
        report.error("missing manifest")
        return {}, []
    text = _manifest_text(directory)
    package_id = _manifest_field(text, "id")
    if package_id != directory.name:
        report.error(
            "manifest id {!r} must equal the lowercase directory name {!r}"
            .format(package_id, directory.name))
    if directory.name != directory.name.lower():
        report.error("package directory name must be lowercase")
    if not package_id:
        report.error("manifest has no id")
    if package_id and package_id != package_id.lower():
        report.error("manifest id must be lowercase")

    raw_name = _manifest_names(text)
    if not raw_name:
        report.error("manifest has no name")
    else:
        if not (raw_name.startswith('"') and raw_name.endswith('"')):
            report.error("manifest name must be quoted")
        value = raw_name.strip('"\'')
        if not value.endswith(" (XS)"):
            report.error("manifest name must end with ' (XS)'")

    files = _manifest_files(text)
    if not files:
        report.error("manifest files list is empty")
    for relative in files:
        path = directory / relative
        if not path.is_file():
            report.error("manifest file does not exist: {}".format(relative))
        else:
            try:
                path.resolve().relative_to(directory.resolve())
            except ValueError:
                report.error(
                    "manifest file escapes the package directory: {}".format(
                        relative))
    yml_files = [name for name in files if name.endswith((".yml", ".yaml"))]
    if not yml_files:
        report.error("manifest files must include a Stash YAML definition")
    for name in yml_files:
        if name != name.split("/")[-1].lower():
            report.error("Stash YAML filename must be lowercase: {}".format(name))
    if not any(name == package_id + "_scraper.py" for name in files):
        report.error(
            "manifest files must include the site script {}.py".format(
                package_id + "_scraper.py"))

    if files:
        digest = hashlib.sha256()
        missing = False
        for relative in files:
            path = directory / relative
            if not path.is_file():
                missing = True
                break
            digest.update(path.read_bytes())
        if not missing:
            stored_hash = _manifest_field(text, "content_hash")
            if stored_hash != digest.hexdigest():
                report.error(
                    "manifest content_hash is stale (expected {})".format(
                        digest.hexdigest()))
    version = _manifest_field(text, "version")
    date = _manifest_field(text, "date")
    if not VERSION_PATTERN.fullmatch(version):
        report.error("manifest version is not YYYYMMDD.HHMMSS: {!r}".format(
            version))
    try:
        parsed_date = dt.datetime.strptime(date, DATE_FORMAT)
    except ValueError:
        parsed_date = None
        report.error("manifest date is not YYYY-MM-DD HH:MM:SS: {!r}".format(
            date))
    if parsed_date is not None and version \
            and version != parsed_date.strftime(VERSION_FORMAT):
        report.error("manifest version {} does not match date {}".format(
            version, date))

    metadata = _manifest_yaml(text).get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    description = str(metadata.get("description") or "").strip()
    if not description:
        report.error("manifest metadata.description is empty")
    category = str(metadata.get("category") or "").strip()
    if category not in CATEGORIES:
        report.error(
            "manifest metadata.category must be one of {}: {!r}".format(
                ", ".join(CATEGORIES), category))
    preferred_raw = str(metadata.get("preferred_phase") or "").strip()
    try:
        preferred_phase = int(preferred_raw)
    except ValueError:
        preferred_phase = None
    if preferred_phase not in (2, 3):
        report.error(
            "manifest metadata.preferred_phase must be 2 or 3: {!r}".format(
                preferred_raw))
    elif category in CATEGORY_PHASES \
            and preferred_phase != CATEGORY_PHASES[category]:
        report.error(
            "manifest metadata.preferred_phase for category {} must be {}".format(
                category, CATEGORY_PHASES[category]))
    words = metadata.get("trigger_words")
    if not isinstance(words, list) or not words:
        report.error("manifest metadata.trigger_words must be a non-empty list")
    else:
        if not all(isinstance(word, str) and word.strip() for word in words):
            report.error(
                "manifest metadata.trigger_words entries must be non-empty strings")
        folded = [str(word).strip().casefold() for word in words]
        if len(folded) != len(set(folded)):
            report.error(
                "manifest metadata.trigger_words contains duplicate keywords")
    supersedes = _manifest_yaml(text).get("supersedes")
    if supersedes is not None:
        if not isinstance(supersedes, dict):
            report.error("manifest supersedes must be a mapping")
        else:
            for key, value in supersedes.items():
                if key not in SUPERSEDES_KEYS:
                    report.error(
                        "manifest supersedes has unknown key {!r}; expected "
                        "{}".format(key, " or ".join(SUPERSEDES_KEYS)))
                    continue
                if not isinstance(value, list) or not value:
                    report.error(
                        "manifest supersedes.{} must be a non-empty list"
                        .format(key))
                    continue
                if not all(isinstance(name, str) and name.strip()
                           for name in value):
                    report.error(
                        "manifest supersedes.{} entries must be non-empty "
                        "strings".format(key))
                    continue
                folded = [name.strip().casefold() for name in value]
                if len(folded) != len(set(folded)):
                    report.error(
                        "manifest supersedes.{} contains duplicates".format(
                            key))
    return {"manifest_text": text, "metadata": metadata,
            "files": files, "name": raw_name.strip('"\'')}, files


def _check_yaml(directory: Path, package_id: str, manifest_name: str,
                report: Report) -> None:
    ymls = sorted(path for path in directory.glob("*.yml"))
    if not ymls:
        report.error("no Stash YAML file found in package directory")
        return
    for yml in ymls:
        if yml.name != yml.name.lower():
            report.error("Stash YAML filename must be lowercase: {}".format(
                yml.name))
        try:
            data = _load_yaml(yml)
        except Exception as exc:
            report.error("{}: could not parse YAML: {}".format(yml.name, exc))
            continue
        if not isinstance(data, dict):
            report.error("{}: YAML must be a mapping".format(yml.name))
            continue
        yaml_name = data.get("name")
        if yaml_name != manifest_name:
            report.error(
                "{}: name {!r} does not match manifest name {!r}".format(
                    yml.name, yaml_name, manifest_name))
        for top_key, value in data.items():
            if top_key == "name":
                continue
            if top_key == "driver":
                if not isinstance(value, dict):
                    report.error(
                        "{}: driver must be a mapping".format(yml.name))
                continue
            if not isinstance(top_key, str) or top_key not in OPERATIONS:
                report.error(
                    "{}: unknown top-level action {!r}".format(
                        yml.name, top_key))
                continue
            if top_key in SINGLE_DEFINITION_ACTIONS \
                    and not isinstance(value, dict):
                report.error(
                    "{}: {} must be a single mapping, not a sequence".format(
                        yml.name, top_key))
                continue
            if top_key in URL_ACTIONS:
                entries = value if isinstance(value, list) else [value]
                if not all(isinstance(entry, dict) and entry.get("url")
                           for entry in entries):
                    report.error(
                        "{}: {} must declare a url filter".format(
                            yml.name, top_key))
            blocks = list(_script_blocks(value, top_key))
            if not blocks:
                report.error(
                    "{}: {} has no script action block".format(
                        yml.name, top_key))
                continue
            for top, action, script in blocks:
                if action != "script":
                    report.error(
                        "{}: {} uses action {!r}, not a script scraper".format(
                            yml.name, top_key, action))
                    continue
                operation = _stash_operation(script)
                if operation is None:
                    report.error(
                        "{}: {} script does not pass --stash".format(
                            yml.name, top_key))
                elif operation != top_key:
                    report.error(
                        "{}: {} script invokes --stash {}, expected {}".format(
                            yml.name, top_key, operation, top_key))
                if f"{package_id}_scraper.py" not in script:
                    report.error(
                        "{}: {} script does not invoke {}.py".format(
                            yml.name, top_key, package_id + "_scraper.py"))


def _check_site_files(directory: Path, package_id: str, report: Report
                      ) -> None:
    readme = directory / "README.md"
    if not readme.is_file() or not readme.read_text(encoding="utf-8").strip():
        report.error("missing README.md")
    tests = directory / "tests"
    if not tests.is_dir() or not any(tests.glob("test_*.py")):
        report.error("missing offline tests under tests/test_*.py")
    script = directory / f"{package_id}_scraper.py"
    if not script.is_file():
        report.error("missing site script {}.py".format(package_id))
        return
    text = script.read_text(encoding="utf-8")
    if ("run_index_cli" not in text and "--index" not in text
            and "main_for(" not in text):
        report.warn(
            "{} does not appear to expose --index discovery".format(
                script.name))
    if "py_common" in text or "AyloAPI" in text:
        report.error(
            "{} depends on community modules (py_common/AyloAPI)".format(
                script.name))
    if not script.stat().st_mode & 0o111:
        report.warn("{} is not executable".format(script.name))


def _check_live_and_family(directory: Path, package_id: str, report: Report,
                           repo_root: Path, metadata: Dict[str, Any]) -> None:
    has_plugin = _has_ytdlp_plugin(directory)
    description = str(metadata.get("description") or "")
    metadata_only = ("metadata-only" in description.casefold()
                     or "no yt-dlp" in description.casefold())
    if metadata_only and has_plugin:
        report.error(
            "description says metadata-only/no yt-dlp but package ships "
            "yt_dlp_plugins")

    family_key = None
    family_plugin = False
    config_path = repo_root / "builder" / "packages.toml"
    config: Dict[str, Any] = {}
    if config_path.is_file():
        try:
            config = tomllib.loads(config_path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            report.error("could not parse packages.toml: {}".format(exc))
    else:
        report.warn("builder/packages.toml not found; skipping family checks")
    site_family = config.get("site_family") or {}
    families = config.get("families") or {}
    if package_id in site_family:
        family_key = str(site_family[package_id])
        family_id = str(families.get(family_key, ""))
        family_dir = repo_root / "scrapers" / family_id if family_id else None
        if not family_id or family_dir is None or not family_dir.is_dir():
            report.error(
                "packages.toml maps {} to family {!r}, but package {!r} "
                "does not exist".format(package_id, family_key, family_id))
        else:
            family_plugin = _has_ytdlp_plugin(family_dir)

    targets_path = repo_root / "builder" / "live_targets.toml"
    target: Dict[str, Any] = {}
    if not targets_path.is_file():
        report.error("missing builder/live_targets.toml")
    else:
        try:
            targets = tomllib.loads(targets_path.read_text(encoding="utf-8"))
            target = (targets.get("packages") or {}).get(package_id) or {}
        except tomllib.TOMLDecodeError as exc:
            report.error("could not parse live_targets.toml: {}".format(exc))
        if not target:
            report.error(
                "no [packages.{}] section in builder/live_targets.toml".format(
                    package_id))
        elif not any(target.get(key) for key in TARGET_KEYS):
            report.error(
                "live target for {} has no scene/performer/group/gallery URL "
                "or search query".format(package_id))
    if target and not has_plugin and not family_plugin \
            and target.get("skip_ytdlp") is not True:
        report.error(
            "no yt-dlp extractor is shipped or provided by the family; set "
            "skip_ytdlp = true in the live target or add an extractor")
    if not has_plugin and not family_plugin and not metadata_only:
        report.warn(
            "package has no extractor and the description does not document "
            "why (metadata-only/no yt-dlp)")

    changelog = repo_root / "CHANGELOG.md"
    display = directory.name
    manifest = directory / "manifest"
    if manifest.is_file():
        raw = _manifest_names(_manifest_text(directory)).strip('"\'')
        if raw.endswith(" (XS)"):
            display = raw[:-len(" (XS)")]
    if changelog.is_file():
        text = changelog.read_text(encoding="utf-8")
        pattern = re.compile(
            r"(?:NEW|UPDATED) SCRAPER:\s*" + re.escape(display),
            re.IGNORECASE)
        if not pattern.search(text):
            report.warn(
                "CHANGELOG.md has no NEW/UPDATED SCRAPER entry for {!r}".format(
                    display))
    else:
        report.warn("CHANGELOG.md not found; skipping changelog check")

    docs = repo_root / "docs" / "SCRAPER-FEATURES.md"
    if docs.is_file():
        if "| " + display + " |" not in docs.read_text(encoding="utf-8"):
            report.warn(
                "docs/SCRAPER-FEATURES.md does not list {!r}; run "
                "python3 builder/build_feature_matrix.py".format(display))
    else:
        report.warn("docs/SCRAPER-FEATURES.md not found")


def check_package(directory: Path, repo_root: Path = ROOT) -> Report:
    directory = Path(directory).resolve()
    report = Report(package=directory.name)
    package_id = directory.name
    if not directory.is_dir():
        report.error("package directory not found: {}".format(directory))
        return report
    manifest_info, _files = _check_manifest(directory, report, repo_root)
    _check_yaml(directory, package_id, manifest_info.get("name", ""), report)
    _check_site_files(directory, package_id, report)
    _check_live_and_family(directory, package_id, report, repo_root,
                           manifest_info.get("metadata") or {})
    return report


def _resolve_package(name: str, repo_root: Path) -> Optional[Path]:
    candidate = Path(name).expanduser()
    if candidate.is_dir():
        return candidate
    direct = repo_root / "scrapers" / name
    if direct.is_dir():
        return direct
    lowered = name.lower()
    for entry in (repo_root / "scrapers").glob("*"):
        if entry.is_dir() and entry.name.lower() == lowered:
            return entry
    return direct


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packages", nargs="+",
                        help="package id, directory name or path to check")
    parser.add_argument("--repo-root", type=Path, default=ROOT,
                        help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    repo_root = args.repo_root.resolve()
    reports = []
    for name in args.packages:
        directory = _resolve_package(name, repo_root)
        reports.append(check_package(directory, repo_root=repo_root))
    for report in reports:
        status = "PASS" if report.ok else "FAIL"
        print("{} {}".format(status, report.package))
        for warning in report.warnings:
            print("  WARN: {}".format(warning))
        for error in report.errors:
            print("  ERROR: {}".format(error))
    failures = [report for report in reports if not report.ok]
    if failures:
        print("{} package(s) failed validation".format(len(failures)))
        return 1
    print("validated {} package(s)".format(len(reports)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

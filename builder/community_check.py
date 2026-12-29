#!/usr/bin/env python3
"""Search for community scrapers covering a site and optionally disable them.

The script inspects community scraper trees (installed Stash packages, a
checkout of the community collection, or the local ``.community-backup``) and
matches candidates against a new or adopted xscrape package by filename stem,
display name and URL domains.  It is intentionally read-only unless
``--disable`` is passed, in which case matching community scrapers are moved
outside the scanned tree into a backup directory.

Examples::

    python3 builder/community_check.py --package freeones
    python3 builder/community_check.py --name "Example Site" --host example.com
    python3 builder/community_check.py --package freeones --root /path/to/community
    python3 builder/community_check.py --package freeones --disable

The ``XSCRAPE_COMMUNITY_SCRAPERS`` environment variable (or ``.env.dev``)
provides extra default roots separated by ``os.pathsep``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlparse

try:
    import yaml
except ImportError:  # pragma: no cover - PyYAML is a test/build dependency
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from local_env import load_local_env  # noqa: E402

load_local_env()

TEXT_SUFFIXES = {".yml", ".yaml", ".py", ".json", ".md", ".ini", ".cfg", ".txt"}
IGNORED_DOMAINS = {
    "github.com", "raw.githubusercontent.com", "schema.org", "www.w3.org",
    "w3.org", "google.com", "fonts.googleapis.com", "fonts.gstatic.com",
    "cloudflare.com", "stashapp.io", "stashapp.com", "github.io",
    "project1content.com", "project1service.com", "jquery.com",
    "jsdelivr.net", "fontawesome.com", "youtube.com", "youtu.be",
    "twitter.com", "x.com", "instagram.com", "discord.gg", "discord.com",
    "example.com", "localhost", "127.0.0.1",
}
IGNORED_DIRS = {"__pycache__", "node_modules", ".git"}
URL_RE = re.compile(
    r"""(?ix)\bhttps?://(?:www\.)?([a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+)""")
NAME_SPLIT_RE = re.compile(r"[^a-z0-9]+")
XS_SUFFIX = " (XS)"
MULTI_PART_SUFFIXES = {"co", "com", "net", "org", "gov", "ac", "edu"}


def normalize_name(value: Any) -> str:
    text = str(value or "").strip()
    if text.endswith(XS_SUFFIX):
        text = text[:-len(XS_SUFFIX)]
    return NAME_SPLIT_RE.sub("", text.casefold())


def normalize_host(value: Any) -> str:
    text = str(value or "").strip().strip("\"'").lower()
    if not text:
        return ""
    if "://" not in text:
        candidate = "https://" + text
    else:
        candidate = text
    try:
        parsed = urlparse(candidate)
        host = parsed.hostname or ""
    except ValueError:
        host = ""
    host = host.rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    return host


def base_domain(host: str) -> str:
    host = normalize_host(host)
    if not host:
        return ""
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in MULTI_PART_SUFFIXES \
            and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host


def _domain_key(host: str) -> str:
    host = normalize_host(host)
    if not host:
        return ""
    return base_domain(host)


def _is_ignored_domain(host: str) -> bool:
    host = normalize_host(host)
    if not host:
        return True
    if host in IGNORED_DOMAINS:
        return True
    return any(host.endswith("." + item) for item in IGNORED_DOMAINS)


def _collect_url_patterns(value: Any) -> List[str]:
    result: List[str] = []
    if isinstance(value, str):
        text = value.strip().strip("\"'")
        if text:
            result.append(text)
    elif isinstance(value, list):
        for item in value:
            result.extend(_collect_url_patterns(item))
    return result


def _pattern_host(pattern: str) -> str:
    text = str(pattern or "").strip().strip("\"'")
    if not text or "{" in text or text.startswith(("$", "./", "../")):
        return ""
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    try:
        parsed = urlparse(text)
        host = parsed.hostname or ""
    except ValueError:
        return ""
    host = normalize_host(host)
    if _is_ignored_domain(host) or "." not in host:
        return ""
    return host


def _read_yaml(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if yaml is not None:
        try:
            return yaml.safe_load(text)
        except Exception:
            pass
    return None


def _walk_yaml_urls(value: Any) -> List[str]:
    urls: List[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("url", "queryURL", "urls"):
                urls.extend(_collect_url_patterns(item))
            if isinstance(item, (dict, list)):
                urls.extend(_walk_yaml_urls(item))
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, (dict, list)):
                urls.extend(_walk_yaml_urls(item))
    return urls


def _scan_script_domains(path: Path) -> List[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    hosts = []
    for match in URL_RE.finditer(text[:400_000]):
        host = normalize_host(match.group(1))
        if host and not _is_ignored_domain(host):
            hosts.append(host)
    return hosts


@dataclass
class Candidate:
    root: Path
    path: Path
    package_dir: Path
    yaml_files: List[Path]
    names: Set[str] = field(default_factory=set)
    domains: Set[str] = field(default_factory=set)
    url_patterns: List[str] = field(default_factory=list)

    def label(self) -> str:
        return self.path.name


@dataclass
class Match:
    candidate: Candidate
    reasons: List[str]
    score: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": str(self.candidate.path),
            "root": str(self.candidate.root),
            "package_dir": str(self.candidate.package_dir),
            "reasons": list(self.reasons),
            "score": self.score,
            "names": sorted(self.candidate.names),
            "domains": sorted(self.candidate.domains),
            "url_patterns": list(self.candidate.url_patterns),
        }


def _package_metadata(directory: Path, include_yaml: bool = True) -> Tuple[Set[str], Set[str], List[str], List[Path]]:
    names: Set[str] = set()
    domains: Set[str] = set()
    patterns: List[str] = []
    yaml_files: List[Path] = []

    for raw in (directory.name,):
        key = normalize_name(raw)
        if key:
            names.add(key)

    manifest = directory / "manifest"
    if manifest.is_file():
        data = _read_yaml(manifest)
        if isinstance(data, dict):
            for field_name in ("id", "name"):
                key = normalize_name(data.get(field_name))
                if key:
                    names.add(key)
            metadata = data.get("metadata")
            if isinstance(metadata, dict):
                for key, value in metadata.items():
                    if "url" in str(key).lower():
                        values = _collect_url_patterns(value)
                        patterns.extend(values)
                        for pattern in values:
                            host = _pattern_host(pattern)
                            if host and not _is_ignored_domain(host):
                                domains.add(host)
        if not domains:
            for match in URL_RE.finditer(manifest.read_text(
                    encoding="utf-8", errors="replace")):
                host = normalize_host(match.group(1))
                if host and not _is_ignored_domain(host):
                    domains.add(host)

    yaml_files = [
        path for path in sorted(directory.rglob("*"))
        if path.is_file() and path.suffix.lower() in {".yml", ".yaml"}
        and not any(part in IGNORED_DIRS for part in path.parts)
    ]
    if include_yaml:
        for path in yaml_files:
            key = normalize_name(path.stem)
            if key:
                names.add(key)
            data = _read_yaml(path)
            if isinstance(data, dict):
                key = normalize_name(data.get("name"))
                if key:
                    names.add(key)
            urls = _walk_yaml_urls(data) if isinstance(data, (dict, list)) else []
            for url in urls:
                patterns.append(url)
                host = _pattern_host(url)
                if host and not _is_ignored_domain(host):
                    domains.add(host)

    for script in sorted(directory.rglob("*.py")):
        if not script.is_file() or any(part in IGNORED_DIRS for part in script.parts):
            continue
        key = normalize_name(script.stem.removesuffix("_scraper"))
        if key:
            names.add(key)
        for host in _scan_script_domains(script):
            domains.add(host)

    return names, domains, patterns, yaml_files


def discover_candidates(roots: Sequence[Path]) -> List[Candidate]:
    candidates: List[Candidate] = []
    seen_paths: Set[Path] = set()

    for root in roots:
        root = Path(root).expanduser()
        if not root.exists():
            continue
        if root.is_file():
            package_dir = root.parent
            names, domains, patterns, yaml_files = _package_metadata(package_dir)
            unit_path = root
            if root.suffix.lower() not in {".yml", ".yaml"}:
                unit_path = root
            for yml in ([root] if root.suffix.lower() in {".yml", ".yaml"}
                        else yaml_files):
                if yml.resolve() in seen_paths:
                    continue
                seen_paths.add(yml.resolve())
                y_names, y_domains, y_patterns, _ = _package_metadata(yml.parent)
                if yml.suffix.lower() in {".yml", ".yaml"}:
                    yaml_data = _read_yaml(yml)
                    if isinstance(yaml_data, dict):
                        key = normalize_name(yaml_data.get("name"))
                        if key:
                            y_names.add(key)
                    key = normalize_name(yml.stem)
                    if key:
                        y_names.add(key)
                    for pattern in _walk_yaml_urls(yaml_data):
                        host = _pattern_host(pattern)
                        if host and not _is_ignored_domain(host):
                            y_domains.add(host)
                candidates.append(Candidate(
                    root=root, path=yml, package_dir=yml.parent,
                    yaml_files=[yml], names=y_names | names,
                    domains=y_domains | domains,
                    url_patterns=list(dict.fromkeys(y_patterns + patterns))))
            continue

        entries = sorted(root.iterdir())
        for entry in entries:
            if entry.name.startswith(".") or entry.name in IGNORED_DIRS:
                continue
            if entry.is_file():
                if entry.suffix.lower() in {".yml", ".yaml"}:
                    key_path = entry.resolve()
                    if key_path in seen_paths:
                        continue
                    seen_paths.add(key_path)
                    data = _read_yaml(entry)
                    names = {normalize_name(entry.stem)}
                    domains: Set[str] = set()
                    patterns: List[str] = []
                    if isinstance(data, dict):
                        names.add(normalize_name(data.get("name")))
                        patterns = _walk_yaml_urls(data)
                        for pattern in patterns:
                            host = _pattern_host(pattern)
                            if host and not _is_ignored_domain(host):
                                domains.add(host)
                    names.discard("")
                    candidates.append(Candidate(
                        root=root, path=entry, package_dir=root,
                        yaml_files=[entry], names=names, domains=domains,
                        url_patterns=patterns))
                elif entry.suffix.lower() == ".py":
                    key_path = entry.resolve()
                    if key_path in seen_paths:
                        continue
                    seen_paths.add(key_path)
                    stem = entry.stem.removesuffix("_scraper")
                    candidates.append(Candidate(
                        root=root, path=entry, package_dir=root,
                        yaml_files=[],
                        names={normalize_name(stem)} - {""},
                        domains=set(_scan_script_domains(entry))))
                continue
            if not entry.is_dir():
                continue
            names, domains, patterns, yaml_files = _package_metadata(
                entry, include_yaml=False)
            if not yaml_files:
                # A directory with only scripts may still be a scraper package.
                py_files = [
                    path for path in sorted(entry.rglob("*.py"))
                    if path.is_file()
                    and not any(part in IGNORED_DIRS for part in path.parts)
                ]
                if not py_files:
                    continue
                key_path = entry.resolve()
                if key_path in seen_paths:
                    continue
                seen_paths.add(key_path)
                candidates.append(Candidate(
                    root=root, path=entry, package_dir=entry,
                    yaml_files=[], names=names, domains=domains,
                    url_patterns=patterns))
                continue
            for yml in yaml_files:
                key_path = yml.resolve()
                if key_path in seen_paths:
                    continue
                seen_paths.add(key_path)
                y_names = set(names)
                y_domains = set(domains)
                y_patterns = list(patterns)
                key = normalize_name(yml.stem)
                if key:
                    y_names.add(key)
                data = _read_yaml(yml)
                if isinstance(data, dict):
                    key = normalize_name(data.get("name"))
                    if key:
                        y_names.add(key)
                y_urls = _walk_yaml_urls(data) if isinstance(data, (dict, list)) else []
                for pattern in y_urls:
                    if pattern not in y_patterns:
                        y_patterns.append(pattern)
                    host = _pattern_host(pattern)
                    if host and not _is_ignored_domain(host):
                        y_domains.add(host)
                y_names.discard("")
                candidates.append(Candidate(
                    root=root, path=yml, package_dir=entry,
                    yaml_files=[yml], names=y_names, domains=y_domains,
                    url_patterns=list(dict.fromkeys(y_patterns))))
    return candidates


def _package_query(package: Path) -> Tuple[Set[str], Set[str]]:
    names, domains, _, _ = _package_metadata(package)
    return names, domains


def _name_match_reasons(query_names: Set[str], candidate_names: Set[str]) -> List[str]:
    reasons = []
    for wanted in sorted(query_names):
        if not wanted:
            continue
        for candidate in sorted(candidate_names):
            if not candidate:
                continue
            if wanted == candidate:
                reasons.append("name: {} == {}".format(wanted, candidate))
            elif len(wanted) >= 4 and wanted in candidate:
                reasons.append("name: {} in {}".format(wanted, candidate))
            elif len(candidate) >= 4 and candidate in wanted:
                reasons.append("name: {} contains {}".format(wanted, candidate))
            if reasons:
                break
        if reasons:
            break
    return reasons


def _domain_match_reasons(query_domains: Set[str], candidate_domains: Set[str]) -> List[str]:
    reasons = []
    wanted_bases = {(_domain_key(host), host) for host in query_domains if host}
    candidate_bases = {(_domain_key(host), host) for host in candidate_domains if host}
    for wanted_base, wanted_host in sorted(wanted_bases):
        for candidate_base, candidate_host in sorted(candidate_bases):
            if wanted_host == candidate_host:
                reasons.append("domain: {}".format(wanted_host))
                return reasons
            if wanted_base and wanted_base == candidate_base:
                reasons.append("domain: {} ~ {}".format(wanted_host, candidate_host))
                return reasons
    return reasons


def find_matches(names: Iterable[str] = (),
                 hosts: Iterable[str] = (),
                 package: Optional[Path] = None,
                 roots: Optional[Sequence[Path]] = None) -> List[Match]:
    query_names = {normalize_name(name) for name in names} - {""}
    query_hosts = {normalize_host(host) for host in hosts} - {""}
    if package is not None:
        package_names, package_domains = _package_query(Path(package))
        query_names |= package_names
        query_hosts |= package_domains
    if not query_names and not query_hosts:
        return []
    search_roots = list(roots) if roots is not None else default_roots()
    matches: List[Match] = []
    for candidate in discover_candidates(search_roots):
        reasons = _name_match_reasons(query_names, candidate.names)
        reasons.extend(_domain_match_reasons(query_hosts, candidate.domains))
        if not reasons:
            continue
        score = 0
        for reason in reasons:
            if reason.startswith("name:"):
                score += 2
            else:
                score += 3
        matches.append(Match(candidate, reasons, score))
    matches.sort(key=lambda item: (-item.score, str(item.candidate.path)))
    return matches


def default_roots(repo_root: Path = ROOT) -> List[Path]:
    roots: List[Path] = []
    configured = os.environ.get("XSCRAPE_COMMUNITY_SCRAPERS", "")
    separators = re.escape(os.pathsep + ",")
    for part in re.split(r"[{}]+".format(separators), configured):
        part = part.strip()
        if part:
            roots.append(Path(part).expanduser())
    backup = Path(repo_root) / ".community-backup"
    roots.append(backup)
    # Preserve order while dropping duplicates.
    seen = set()
    result = []
    for path in roots:
        key = str(path)
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def _unique_destination(destination: Path) -> Path:
    if not destination.exists():
        return destination
    for index in range(1, 1000):
        candidate = destination.with_name(
            "{}.{}".format(destination.name, index))
        if not candidate.exists():
            return candidate
    raise RuntimeError("could not find a free backup name for {}".format(
        destination))


def disable_matches(matches: Sequence[Match],
                    backup_dir: Path,
                    dry_run: bool = False) -> List[Tuple[Path, Path]]:
    """Move matched community scrapers out of their scanned roots.

    A package directory with one YAML file is moved as a whole.  Multi-YAML
    packages only lose the matched YAML files, leaving unrelated scrapers in
    the package intact.  Already-backed-up trees are refused.
    """
    backup_dir = Path(backup_dir)
    moved: List[Tuple[Path, Path]] = []
    # Group matches by package dir to decide between directory and YAML moves.
    by_parent: Dict[Path, List[Match]] = {}
    for match in matches:
        by_parent.setdefault(match.candidate.package_dir.resolve(), []).append(match)

    for parent, parent_matches in sorted(by_parent.items()):
        all_yaml = [
            path.resolve() for path in Path(parent).rglob("*")
            if path.is_file() and path.suffix.lower() in {".yml", ".yaml"}
            and not any(part in IGNORED_DIRS for part in path.parts)
        ]
        matched_paths = {match.candidate.path.resolve() for match in parent_matches}
        move_dir = (
            Path(parent).is_dir()
            and all_yaml
            and set(all_yaml) == matched_paths
            and all(match.candidate.package_dir.resolve() == parent
                    for match in parent_matches)
        )
        if move_dir:
            targets = [(Path(parent), backup_dir / Path(parent).name)]
        else:
            targets = []
            for match in parent_matches:
                path = match.candidate.path
                relative = path.name
                if path.parent != Path(parent):
                    relative = str(path.relative_to(parent))
                targets.append((path, backup_dir / Path(parent).name / relative))
        backup_resolved = backup_dir.resolve()
        for source, destination in targets:
            source = Path(source)
            if not source.exists():
                continue
            resolved_source = source.resolve()
            if (resolved_source == backup_resolved
                    or backup_resolved in resolved_source.parents):
                print(
                    "refusing to disable a scraper already under the backup "
                    "directory: {}".format(source), file=sys.stderr)
                continue
            destination = _unique_destination(Path(destination))
            if dry_run:
                print("would move {} -> {}".format(source, destination))
            else:
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(source), str(destination))
                print("disabled: moved {} -> {}".format(source, destination))
            moved.append((source, destination))
    return moved


def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path,
                        help="xscrape package directory or manifest path to query")
    parser.add_argument("--id", dest="ids", action="append", default=[],
                        help="package/site id to match (repeatable)")
    parser.add_argument("--name", dest="names", action="append", default=[],
                        help="display name to match (repeatable)")
    parser.add_argument("--host", dest="hosts", action="append", default=[],
                        help="site host or domain to match (repeatable)")
    parser.add_argument("--root", dest="roots", action="append", default=[],
                        type=Path,
                        help="community scraper tree to scan (repeatable)")
    parser.add_argument("--json", action="store_true",
                        help="print matches as JSON")
    parser.add_argument("--fail-on-match", action="store_true",
                        help="exit 1 when any matching community scraper is found")
    parser.add_argument("--disable", action="store_true",
                        help="move matching community scrapers to the backup dir")
    parser.add_argument("--backup-dir", type=Path, default=ROOT / ".community-backup",
                        help="destination for --disable (default: .community-backup)")
    parser.add_argument("--dry-run", action="store_true",
                        help="with --disable, only print the moves")
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    package: Optional[Path] = None
    if args.package:
        package = args.package.expanduser()
        if not package.exists() and os.sep not in str(args.package):
            direct = ROOT / "scrapers" / str(args.package).lower()
            if direct.is_dir():
                package = direct
            else:
                matches = [
                    entry for entry in (ROOT / "scrapers").glob("*")
                    if entry.is_dir()
                    and entry.name.lower() == str(args.package).lower()
                ]
                if matches:
                    package = matches[0]
        if package.is_file():
            package = package.parent
        if not package.is_dir():
            print("error: package directory not found: {}".format(package),
                  file=sys.stderr)
            return 2
    names = list(args.names) + list(args.ids)
    hosts = list(args.hosts)
    roots = list(args.roots) if args.roots else default_roots()
    matches = find_matches(names=names, hosts=hosts, package=package,
                           roots=roots)
    if args.json:
        print(json.dumps([match.to_dict() for match in matches], indent=2))
    else:
        print("query: names={} domains={}".format(
            sorted({normalize_name(name) for name in names} - {""}),
            sorted({normalize_host(host) for host in hosts} - {""})))
        if not matches:
            print("no matching community scrapers found in: {}".format(
                ", ".join(str(root) for root in roots) or "(no roots)"))
        else:
            for match in matches:
                print("- {} [{}] {}".format(
                    match.candidate.path, match.score, "; ".join(match.reasons)))
    def is_backed_up(match: Match) -> bool:
        try:
            match.candidate.path.resolve().relative_to(
                args.backup_dir.expanduser().resolve())
            return True
        except ValueError:
            return False

    active_matches = [match for match in matches if not is_backed_up(match)]
    if args.disable:
        if not active_matches:
            print("nothing to disable")
        else:
            backup = args.backup_dir.expanduser()
            if not args.dry_run:
                backup.mkdir(parents=True, exist_ok=True)
            disable_matches(active_matches, backup, dry_run=args.dry_run)
    if args.fail_on_match and active_matches:
        return 1
    return 2 if (args.disable and not active_matches) else 0


if __name__ == "__main__":
    raise SystemExit(main())

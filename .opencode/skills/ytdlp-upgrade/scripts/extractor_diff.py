#!/usr/bin/env python3
"""Diff two yt-dlp releases and map extractor changes to xscrape packages.

Downloads the two wheels from PyPI (using the getdown virtualenv's pip),
extracts them into a cache directory, compares the bundled extractors, and
reports which xscrape packages reference a changed extractor by domain, class
name, official module import, or a same-named local yt-dlp plugin.

Examples::

    # Compare the previous getdown version with the installed one
    python3 .opencode/skills/ytdlp-upgrade/scripts/extractor_diff.py \
        --from 2026.12.6

    # Compare arbitrary releases
    python3 .../extractor_diff.py --from 2025.04.30 --to 2026.12.06 --out /tmp/audit.md
    python3 .../extractor_diff.py --from 2026.12.6 --to 2026.12.8.232658.dev0 --json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from difflib import unified_diff
from pathlib import Path

DEFAULT_GETDOWN = Path("/home/jared/getdown")
NO_PROXY_DEFAULT = "localhost,127.0.0.1,::1,10.10.0.0/16,flaresolverr,jellyfin"

REGISTRY_FILES = {
    "extractor/_extractors.py",
    "extractor/lazy_extractors.py",
}

PACKAGE_SKIP = {
    "disabled", "dist", "docs", "logs", "plugins", "tools", "torrent",
    "getdown", "orchestrator",
}

DOMAIN_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])"
    r"((?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?\.)+[A-Za-z]{2,63})"
    r"(?![A-Za-z0-9_.-])"
)
FILE_SUFFIXES = {
    "py", "pyc", "js", "json", "m3u8", "mpd", "mp4", "webm", "m4a", "mp3",
    "jpg", "jpeg", "png", "gif", "svg", "css", "html", "htm", "xml", "txt",
    "md", "sh", "toml", "yml", "yaml", "zip", "whl", "gz", "tar",
}


def repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


def setup_proxy(env_file: Path | None) -> None:
    if env_file is not None:
        load_env_file(env_file)
    existing = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    merged = ",".join(part for part in (existing, NO_PROXY_DEFAULT) if part)
    os.environ["NO_PROXY"] = merged
    os.environ["no_proxy"] = merged


def version_key(version: str) -> tuple:
    parts = re.findall(r"\d+|[a-zA-Z]+", version)
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.lower()) for part in parts
    )


def installed_version(venv: Path) -> str | None:
    python = venv / "bin" / "python"
    result = subprocess.run(
        [str(python), "-c", "import yt_dlp; print(yt_dlp.version.__version__)"],
        capture_output=True, text=True, timeout=60,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def public_key(value: str) -> tuple:
    match = re.match(r"[\d.]+", value)
    numbers = (match.group(0) if match else value).strip(".").split(".")
    return tuple(int(part) for part in numbers if part.isdigit())


def fetch_releases() -> dict:
    request = urllib.request.Request(
        "https://pypi.org/pypi/yt-dlp/json",
        headers={"User-Agent": "xscrape-ytdlp-audit/1.0"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return json.load(response)


def canonical_version(version: str) -> str:
    """Map yt-dlp's short runtime version to the exact PyPI release name.

    Nightlies report ``2026.12.08.232658`` at runtime but are published as
    ``2026.12.8.232658.dev0``.  Without this, ``pip download`` cannot resolve
    the installed version.
    """
    releases = fetch_releases().get("releases", {})
    if version in releases:
        return version
    key = public_key(version)
    matches = [candidate for candidate in releases if public_key(candidate) == key]
    if matches:
        return max(matches, key=version_key)
    return version


def download_wheel(version: str, dest: Path, venv: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    for wheel in dest.glob(f"yt_dlp-{version}-*.whl"):
        return wheel
    python = venv / "bin" / "python"
    cmd = [
        str(python), "-m", "pip", "download", "--no-deps",
        "--only-binary=:all:", "-d", str(dest), f"yt-dlp=={version}",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        sys.stderr.write(result.stdout)
        sys.stderr.write(result.stderr)
        raise SystemExit(f"failed to download yt-dlp {version}")
    wheels = sorted(dest.glob(f"yt_dlp-{version}-*.whl"))
    if not wheels:
        raise SystemExit(f"pip did not produce a wheel for yt-dlp {version}")
    return wheels[0]


def extract_wheel(wheel: Path, dest: Path) -> Path:
    target = dest / wheel.name.replace("-py3-none-any.whl", "")
    if (target / "yt_dlp" / "extractor").is_dir():
        return target
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(target)
    return target


def read_tree(root: Path) -> dict[str, bytes]:
    files = {}
    base = root / "yt_dlp"
    for path in base.rglob("*.py"):
        files[path.relative_to(base).as_posix()] = path.read_bytes()
    return files


def line_delta(old: bytes | None, new: bytes | None) -> tuple[int, int]:
    old_lines = old.decode("utf-8", "replace").splitlines() if old else []
    new_lines = new.decode("utf-8", "replace").splitlines() if new else []
    added = removed = 0
    for line in unified_diff(old_lines, new_lines, lineterm=""):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed


def class_names(data: bytes | None) -> list[str]:
    if not data:
        return []
    text = data.decode("utf-8", "replace")
    return sorted(set(re.findall(r"^class\s+([A-Za-z_]\w*)\s*\(", text, re.M)))


def valid_url_domains(data: bytes | None) -> list[str]:
    if not data:
        return []
    text = data.decode("utf-8", "replace")
    domains: set[str] = set()
    pattern = re.compile(
        r"_VALID_URL\s*=\s*(.*?)(?=\n\s*\n|\n\s*class\s|\n\s*def\s|\n\s*_TESTS)",
        re.S,
    )
    for match in pattern.finditer(text):
        # Regex literals escape the dots (``spwn\\.jp``); normalise them so the
        # domain scanner works on both escaped and plain URLs.
        chunk = match.group(1).replace("\\.", ".")
        for domain in DOMAIN_RE.findall(chunk):
            domain = domain.lower().rstrip(".")
            if domain.rsplit(".", 1)[-1] in FILE_SUFFIXES:
                continue
            domains.add(domain)
    return sorted(domains)


def package_dirs(repo: Path) -> list[Path]:
    packages = []
    for path in sorted(repo.iterdir()):
        if not path.is_dir() or path.name.startswith((".", "_")):
            continue
        if path.name in PACKAGE_SKIP or path.name.endswith("-legacy"):
            continue
        if (path / "manifest").is_file():
            packages.append(path)
    return packages


def package_text(package: Path) -> str:
    chunks = []
    for pattern in ("*.py", "*.yml", "*.yaml"):
        for path in package.rglob(pattern):
            if "__pycache__" in path.parts:
                continue
            try:
                if path.stat().st_size > 2_000_000:
                    continue
                chunks.append(path.read_text(encoding="utf-8", errors="replace"))
            except OSError:
                continue
    return "\n".join(chunks).lower()


def match_packages(
    repo: Path, packages: list[Path], texts: dict[Path, str],
    rel: str, classes: list[str], domains: list[str],
) -> list[str]:
    stem = Path(rel).stem
    imports = f"yt_dlp.extractor.{stem}".lower()
    exact_plugin = f"yt_dlp_plugins/extractor/{stem}.py"
    matches = []
    for package in packages:
        text = texts[package]
        reasons = []
        plugin_path = package / "yt_dlp_plugins" / "extractor" / f"{stem}.py"
        if plugin_path.is_file():
            reasons.append("same-named plugin")
        if imports in text:
            reasons.append("imports official module")
        if any(cls.lower() in text for cls in classes if len(cls) > 4):
            reasons.append("references class")
        hit_domains = [domain for domain in domains if domain and domain in text]
        if hit_domains:
            reasons.append("mentions " + ", ".join(hit_domains[:3]))
        if reasons:
            matches.append(f"{package.name} ({'; '.join(dict.fromkeys(reasons))})")
    return matches


def build_report(repo: Path, old_version: str, new_version: str, old_root: Path,
                 new_root: Path) -> dict:
    old_files = read_tree(old_root)
    new_files = read_tree(new_root)
    all_rels = set(old_files) | set(new_files)

    core = []
    registry = []
    added = []
    removed = []
    modified = []

    for rel in sorted(all_rels):
        old = old_files.get(rel)
        new = new_files.get(rel)
        if old == new:
            continue
        if rel in REGISTRY_FILES:
            registry.append(rel)
            continue
        if rel == "extractor/common.py" or not rel.startswith("extractor/"):
            added_lines, removed_lines = line_delta(old, new)
            core.append({
                "path": rel,
                "change": "added" if old is None else "removed" if new is None else "modified",
                "added": added_lines,
                "removed": removed_lines,
            })
            continue
        entry = {
            "path": rel,
            "change": "added" if old is None else "removed" if new is None else "modified",
            "added": line_delta(old, new)[0],
            "removed": line_delta(old, new)[1],
            "classes": class_names(new or old),
            "domains": valid_url_domains(new or old),
        }
        if old is None:
            added.append(entry)
        elif new is None:
            removed.append(entry)
        else:
            modified.append(entry)

    packages = package_dirs(repo)
    texts = {package: package_text(package) for package in packages}
    for entry in added + removed + modified:
        entry["packages"] = match_packages(
            repo, packages, texts, entry["path"],
            entry["classes"], entry["domains"],
        )

    return {
        "old": old_version,
        "new": new_version,
        "packages_scanned": [package.name for package in packages],
        "core": core,
        "registry": registry,
        "added": added,
        "removed": removed,
        "modified": modified,
    }


def format_markdown(report: dict) -> str:
    def shorten(values: list[str], limit: int = 6) -> str:
        if not values:
            return "—"
        text = ", ".join(values[:limit])
        if len(values) > limit:
            text += f", +{len(values) - limit}"
        return text

    def rows(entries: list[dict]) -> list[str]:
        lines = []
        for entry in entries:
            modules = entry["classes"] or [Path(entry["path"]).stem]
            if entry["domains"]:
                modules = modules + entry["domains"]
            packages = entry.get("packages") or []
            lines.append(
                "| `{}` | {} | +{}/-{} | {} | {} |".format(
                    entry["path"],
                    entry["change"],
                    entry["added"],
                    entry["removed"],
                    shorten(modules, 4),
                    "<br>".join(packages) if packages else "—",
                )
            )
        return lines

    out = [
        f"## yt-dlp extractor delta: {report['old']} → {report['new']}",
        "",
        f"- Extractor modules added: **{len(report['added'])}**",
        f"- Extractor modules removed: **{len(report['removed'])}**",
        f"- Extractor modules modified: **{len(report['modified'])}**",
        f"- Non-extractor/core files changed: **{len(report['core'])}**",
        f"- xscrape packages scanned: {len(report['packages_scanned'])}",
        "",
    ]
    if report["core"]:
        out += ["### Core changes", "", "| File | Change | Lines |", "| --- | --- | --- |"]
        for entry in report["core"]:
            out.append(
                f"| `{entry['path']}` | {entry['change']} | +{entry['added']}/-{entry['removed']} |"
            )
        out.append("")
    if report["registry"]:
        out += [
            "### Registry changes",
            "",
            "Only extractor registration lists changed: "
            + ", ".join(f"`{path}`" for path in report["registry"]),
            "",
        ]
    for title, entries in (
        ("Added extractors", report["added"]),
        ("Removed extractors", report["removed"]),
        ("Modified extractors", report["modified"]),
    ):
        out += [f"### {title}", ""]
        if not entries:
            out += ["_None._", ""]
            continue
        out += [
            "| Extractor | Change | Lines | Classes / domains | xscrape packages |",
            "| --- | --- | --- | --- | --- |",
        ]
        out += rows(entries)
        out.append("")
    matched = [
        entry for entry in report["added"] + report["removed"] + report["modified"]
        if entry.get("packages")
    ]
    out += ["### xscrape relevance", ""]
    if matched:
        for entry in matched:
            out.append(
                f"- `{entry['path']}`: " + ", ".join(entry["packages"])
            )
    else:
        out.append(
            "No changed extractor is referenced by an xscrape package, imported by a "
            "local plugin, or shares a name with a local extractor."
        )
    out.append("")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="old_version",
                        help="baseline version (default: last upgrade in "
                             "logs/ytdlp-upgrade-last.json)")
    parser.add_argument("--to", dest="new_version",
                        help="target version (default: installed in the venv)")
    parser.add_argument("--repo", type=Path, default=repo_root())
    parser.add_argument("--getdown", type=Path, default=DEFAULT_GETDOWN)
    parser.add_argument("--venv", type=Path, default=None)
    parser.add_argument("--env-file", type=Path, default=None)
    parser.add_argument("--state-file", type=Path, default=None,
                        help="upgrade state file written by upgrade_ytdlp.py")
    parser.add_argument("--cache-dir", type=Path,
                        default=Path(tempfile.gettempdir()) / "xscrape-ytdlp-audit")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of markdown")
    parser.add_argument("--out", type=Path, help="write the markdown report to this file")
    args = parser.parse_args()

    repo = args.repo.resolve()
    env_file = args.env_file
    if env_file is None:
        candidate = repo / ".env.dev"
        env_file = candidate if candidate.is_file() else None
    setup_proxy(env_file)

    venv = args.venv or (args.getdown / ".venv")
    installed = installed_version(venv)
    old_version = args.old_version
    if not old_version:
        state_file = args.state_file or (repo / "logs" / "ytdlp-upgrade-last.json")
        try:
            state = json.loads(state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise SystemExit(
                "--from is required (no readable upgrade state at "
                f"{state_file})"
            )
        before = state.get("before")
        target = state.get("target")
        old_version = before if before and before != target else target
    if not old_version:
        raise SystemExit("could not determine the baseline yt-dlp version")
    old_version = canonical_version(old_version)

    new_version = args.new_version or installed
    if not new_version:
        raise SystemExit("could not determine the installed yt-dlp version")
    new_version = canonical_version(new_version)

    cache = args.cache_dir
    cache.mkdir(parents=True, exist_ok=True)
    old_wheel = download_wheel(old_version, cache, venv)
    new_wheel = download_wheel(new_version, cache, venv)
    old_root = extract_wheel(old_wheel, cache)
    new_root = extract_wheel(new_wheel, cache)

    report = build_report(repo, old_version, new_version, old_root, new_root)
    if args.json:
        output = json.dumps(report, indent=2)
    else:
        output = format_markdown(report)
    if args.out:
        args.out.write_text(output + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())

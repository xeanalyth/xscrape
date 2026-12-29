#!/usr/bin/env python3
"""Scaffold a new or adopted xscrape package.

The generated package follows the repository conventions: lowercase package
id, ``<name> (XS)`` display name, script-only Stash YAML using
``--stash <camelCaseOperation>`` and ``--index`` support, README, tests and a
valid manifest with its metadata (category, preferred phase and trigger words)
and content hash already populated.  It never copies community scraper
code: ``--adopt-from`` only records which community package was inspected so
the README can document the rewrite.

The command is a scaffold, not a finished scraper.  The generated parser
functions return empty results until the site-specific fetching and mapping
are implemented.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "builder"))
sys.path.insert(0, str(ROOT / "tools"))

import community_check  # noqa: E402
from select_packages import family_map  # noqa: E402

OPERATIONS = [
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "galleryByURL",
    "galleryByFragment",
    "imageByURL",
    "imageByFragment",
    "groupByURL",
    "performerByURL",
    "performerByName",
    "performerByFragment",
]
DEFAULT_ACTIONS = [
    "sceneByURL",
    "sceneByName",
    "sceneByFragment",
    "sceneByQueryFragment",
    "galleryByURL",
    "galleryByFragment",
    "performerByURL",
    "performerByName",
    "performerByFragment",
]
URL_ACTION_KIND = {
    "sceneByURL": "scene",
    "galleryByURL": "gallery",
    "imageByURL": "image",
    "groupByURL": "group",
    "performerByURL": "performer",
}


def normalize_pattern(value: str) -> str:
    text = str(value or "").strip().strip("\"'")
    text = re.sub(r"^https?://", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^www\.", "", text, flags=re.IGNORECASE)
    return text.strip()


def normalize_host(value: str) -> str:
    text = str(value or "").strip().strip("\"'")
    text = re.sub(r"^https?://", "", text, flags=re.IGNORECASE)
    text = text.split("/", 1)[0]
    text = re.sub(r"^www\.", "", text, flags=re.IGNORECASE)
    return text.lower().rstrip(".")


def derive_trigger_words(display: str) -> List[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", display)
    spaced = " ".join(spaced.split())
    compact = "".join(display.split())
    words: List[str] = []
    for word in (compact, spaced):
        if word and word.casefold() not in {item.casefold() for item in words}:
            words.append(word)
    return words


def normalize_trigger_words(values: Iterable[str]) -> List[str]:
    result: List[str] = []
    seen = set()
    for value in values:
        text = " ".join(str(value or "").split())
        key = text.casefold()
        if text and key not in seen:
            seen.add(key)
            result.append(text)
    return result


def _yaml_quote(value: str) -> str:
    return '"{}"'.format(str(value).replace("\\", "\\\\").replace('"', '\\"'))


def _toml_string(value: str) -> str:
    return '"{}"'.format(str(value).replace("\\", "\\\\").replace('"', '\\"'))


def _render_yaml(package_id: str, display: str, actions: Sequence[str],
                 patterns: Dict[str, List[str]]) -> str:
    name = "{} (XS)".format(display)
    lines = [
        "name: {}".format(_yaml_quote(name)),
        "",
        "# Script-only Stash actions using the explicit --stash protocol.",
        "# TODO: adjust URL patterns to the live site's canonical shapes.",
    ]
    script = f"{package_id}_scraper.py"
    for action in actions:
        kind = URL_ACTION_KIND.get(action)
        if kind:
            urls = patterns.get(kind) or []
            if not urls:
                raise ValueError(
                    "action {} needs at least one {} URL pattern".format(
                        action, kind))
            lines.extend([
                "",
                "{}:".format(action),
                "  - action: script",
                "    url:",
            ])
            for pattern in urls:
                lines.append("      - {}".format(pattern))
            lines.extend([
                "    script:",
                "      - python3",
                "      - {}".format(script),
                "      - --stash",
                "      - {}".format(action),
            ])
        else:
            lines.extend([
                "",
                "{}:".format(action),
                "  action: script",
                "  script:",
                "    - python3",
                "    - {}".format(script),
                "    - --stash",
                "    - {}".format(action),
            ])
    return "\n".join(lines) + "\n"


def _render_script(package_id: str, display: str, host: str,
                   actions: Sequence[str]) -> str:
    actions_literal = ",\n".join("    {!r}".format(action) for action in actions)
    base = "https://www.{}".format(host) if host else "https://example.com"
    return f'''#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Stash script scraper for {display} ({host or 'site host'}).

This scaffold implements the Stash protocol and index CLI.
Replace the TODO functions with the site-specific requests and parsers.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

for _base in (Path(__file__).resolve().parent,
              Path(__file__).resolve().parents[1]):
    _shared = _base / "_xscrape_shared"
    if (_shared / "xscrape_common").is_dir():
        if str(_shared) not in sys.path:
            sys.path.insert(0, str(_shared))
        break

from xscrape_common.index import run_index_cli
from xscrape_common.tags import normalise_tag_list

BASE = {base!r}

STASH_ACTIONS = (
{actions_literal},
)
SEARCH_ACTIONS = ("sceneByName", "performerByName")


def _scene_from_url(url: str) -> Dict[str, Any]:
    # TODO: fetch `url` (honouring the standard proxy environment variables)
    # and map the title, details, date, duration, image, studio, performers
    # and tags to the Stash scene schema.
    return {{}}


def _scene_search(name: str) -> List[Dict[str, Any]]:
    # TODO: search the site and return lightweight scene result objects.
    return []


def _scene_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in payload.get("urls") or []:
        result = _scene_from_url(str(url))
        if result:
            return result
    title = str(payload.get("title") or "")
    if title:
        results = _scene_search(title)
        return results[0] if results else {{}}
    return {{}}


def _gallery_from_url(url: str) -> Dict[str, Any]:
    # TODO: map gallery pages if the site separates them from scenes.
    scene = _scene_from_url(url)
    keys = ("title", "code", "details", "urls", "date", "studio", "tags",
            "performers")
    return {{key: scene[key] for key in keys if scene.get(key)}}


def _performer_from_url(url: str) -> Dict[str, Any]:
    # TODO: fetch a performer/model page and map name, urls, details,
    # birthdate, country, measurements, height, weight, images and tags.
    return {{}}


def _performer_search(name: str) -> List[Dict[str, Any]]:
    # TODO: search performers and return lightweight performer result objects.
    return []


def _performer_from_fragment(payload: Dict[str, Any]) -> Dict[str, Any]:
    for url in payload.get("urls") or []:
        result = _performer_from_url(str(url))
        if result:
            return result
    name = str(payload.get("name") or "")
    if name:
        results = _performer_search(name)
        return results[0] if results else {{}}
    return {{}}


def _group_from_url(url: str) -> Dict[str, Any]:
    # TODO: map a movie/series URL to the Stash group schema if supported.
    return {{}}


def _image_from_url(url: str) -> Dict[str, Any]:
    # TODO: map an image upload page if the site exposes one.
    return {{}}


def _with_normalised_tags(value: Any) -> Any:
    if isinstance(value, dict):
        result = {{}}
        for key, item in value.items():
            if key == "tags" and isinstance(item, list):
                result[key] = normalise_tag_list(item)
            else:
                result[key] = _with_normalised_tags(item)
        return result
    if isinstance(value, list):
        return [_with_normalised_tags(item) for item in value]
    return value


def run_action(action: str, payload: Dict[str, Any]) -> Any:
    if action == "sceneByURL":
        return _scene_from_url(str(payload.get("url") or ""))
    if action == "sceneByName":
        return _scene_search(str(payload.get("name") or ""))
    if action == "sceneByFragment":
        return _scene_from_fragment(payload)
    if action == "sceneByQueryFragment":
        return _scene_from_fragment(payload) or None
    if action == "galleryByURL":
        return _gallery_from_url(str(payload.get("url") or ""))
    if action == "galleryByFragment":
        scene = _scene_from_fragment(payload)
        if not scene:
            return None
        return _gallery_from_url(str((scene.get("urls") or [""])[0]))
    if action == "imageByURL":
        return _image_from_url(str(payload.get("url") or ""))
    if action == "imageByFragment":
        for url in payload.get("urls") or []:
            result = _image_from_url(str(url))
            if result:
                return result
        return None
    if action == "groupByURL":
        return _group_from_url(str(payload.get("url") or ""))
    if action == "performerByURL":
        return _performer_from_url(str(payload.get("url") or ""))
    if action == "performerByName":
        return _performer_search(str(payload.get("name") or ""))
    if action == "performerByFragment":
        return _performer_from_fragment(payload)
    raise ValueError("unsupported operation: {{}}".format(action))


def main(argv: Optional[Sequence[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    index_result = run_index_cli(arguments, __file__)
    if index_result is not None:
        return index_result

    parser = argparse.ArgumentParser(
        description="Scrape {display} metadata for Stash script scrapers.")
    parser.add_argument("--stash", required=True, choices=STASH_ACTIONS)
    args = parser.parse_args(arguments)

    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print("ERROR: invalid Stash input JSON: {{}}".format(error),
              file=sys.stderr)
        return 1
    if not isinstance(payload, dict):
        print("ERROR: Stash input must be a JSON object", file=sys.stderr)
        return 1

    search_action = args.stash in SEARCH_ACTIONS
    try:
        result = run_action(args.stash, payload)
    except Exception as error:  # keep Stash batches alive
        print("ERROR: operation {{}} failed: {{}}".format(args.stash, error),
              file=sys.stderr)
        result = None
    if result is None:
        result = [] if search_action else {{}}
    print(json.dumps(_with_normalised_tags(result)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _render_readme(package_id: str, display: str, host: str,
                   actions: Sequence[str], *, metadata_only: bool,
                   adopt_from: Optional[str],
                   matches: Sequence[community_check.Match],
                   scanned_roots: Sequence[Path]) -> str:
    lines = [
        f"# {display} scraper",
        "",
        f"Stash metadata scraper for **{host or display}**"
        + (" (metadata-only; no yt-dlp extractor)." if metadata_only else "."),
        "",
        "## Contents",
        "",
        "| Path | Purpose |",
        "| --- | --- |",
        f"| `{package_id}.yml` | Stash script scraper definition. |",
        f"| `{package_id}_scraper.py` | Site parser and `--stash` CLI. |",
        "| `manifest` | Stash package manifest. |",
        "| `tests/` | Offline package tests plus recorded fixtures. |",
        "",
        "## Community check",
        "",
    ]
    if adopt_from:
        lines.append(
            f"Adopted from the community scraper at `{adopt_from}` as a "
            "rewrite into the xscrape script-scaper conventions. The "
            "community copy must be disabled before deploying; run "
            f"`python3 builder/community_check.py --package {package_id} "
            "--disable` to move it out of the scrapers tree.")
    elif matches:
        lines.append(
            "Potential covering community scraper(s) were found during "
            "scaffolding. Review them before publishing; if this package is "
            "an adoption, record the rewrite here and disable the community "
            "copy:")
        lines.append("")
        for match in matches:
            lines.append(
                f"- `{match.candidate.path}` ({'; '.join(match.reasons)})")
    else:
        scanned = ", ".join(f"`{root}`" for root in scanned_roots) or "none"
        lines.append(
            "No covering community scraper was found in the scanned roots "
            f"({scanned}). Keep this section updated if a community scraper "
            "appears later.")
    lines.extend([
        "",
        "## Stash actions",
        "",
    ])
    for action in actions:
        lines.append(f"- `{action}`")
    lines.extend([
        "",
        "Implement the TODO functions in "
        f"`{package_id}_scraper.py` so each action returns Stash-compatible "
        "metadatas. URL, name, fragment and query-fragment actions should "
        "return `{}` or `[]` on a miss rather than `null`.",
        "",
        "## Trigger words",
        "",
        "The manifest `metadata.trigger_words` list advertises the default "
        "filename keywords for Scrape Orchestrator. Keep joined and spaced "
        "forms of multi-word brands in the list.",
        "",
        "## Index discovery",
        "",
        f"`{package_id}_scraper.py --index` lists content links from the "
        "index URL declared in the manifest.",
        "",
        "## Proxy and media",
        "",
        "Honour the standard `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` "
        "environment variables (upper and lower case) and support a "
        f"site-specific override such as `{package_id.upper()}_PROXY`.",
    ])
    if metadata_only:
        lines.extend([
            "",
            "Full media is paywalled or unavailable, so this package is "
            "metadata-only and does not ship an extractor. Set "
            "`skip_ytdlp = true` in the live target.",
        ])
    else:
        lines.extend([
            "",
            "Check whether a bundled yt-dlp extractor covers the site before "
            "adding a local `yt_dlp_plugins/extractor/` extractor.",
        ])
    lines.extend([
        "",
        "## Tests",
        "",
        "```sh",
        f"python3 -m pytest scrapers/{package_id}/tests -q",
        "```",
        "",
        "Before committing, run `python3 builder/check_package.py "
        f"{package_id}`, then update `CHANGELOG.md`, the feature matrix and "
        "the manifest version.",
        "",
    ])
    return "\n".join(lines)


def _render_tests(package_id: str, actions: Sequence[str], category: str,
                  preferred_phase: int, metadata_only: bool) -> str:
    expected_actions = ", ".join(repr(action) for action in actions)
    no_ytdlp = (
        "\n\ndef test_package_ships_no_ytdlp_extractor():\n"
        "    assert not (ROOT / \"yt_dlp_plugins\").exists()\n"
        if metadata_only else ""
    )
    return f'''import hashlib
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {{digest.hexdigest()}}" in manifest


def test_manifest_metadata_fields():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    assert "  category: {category}" in manifest
    assert "  preferred_phase: {preferred_phase}" in manifest
    assert "  trigger_words:" in manifest


def test_yaml_declares_expected_stash_actions():
    text = (ROOT / "{package_id}.yml").read_text(encoding="utf-8")
    for action in ({expected_actions},):
        assert f"{{action}}:" in text
    assert "--stash" in text


def test_wrapper_selects_the_site_config():
    text = (ROOT / "{package_id}_scraper.py").read_text(encoding="utf-8")
    assert 'main_for("{package_id}")' in text or "def main(" in text
{no_ytdlp}'''


def _render_plugin(package_id: str, host: str) -> str:
    host = host or "example.com"
    valid = r"https?://(?:www\.)?" + re.escape(host) + r"/(?P<id>[^/?#]+)"
    return f'''# SPDX-License-Identifier: AGPL-3.0-or-later
"""yt-dlp extractor scaffold for {package_id}."""

from __future__ import annotations

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError


class {package_id.capitalize()}IE(InfoExtractor):
    _VALID_URL = r"{valid}"

    def _real_extract(self, url):
        # TODO: parse the page/API response and return formats and metadata.
        video_id = self._match_id(url)
        raise ExtractorError(
            "{{}} extractor is not implemented yet".format(video_id),
            expected=True)
'''


def _update_manifest(package_dir: Path, package_id: str, display: str,
                     host: str, patterns: Dict[str, List[str]],
                     metadata_only: bool, description: Optional[str],
                     index_url: Optional[str], files: List[str],
                     trigger_words: Sequence[str], category: str,
                     preferred_phase: int) -> None:
    name = "{} (XS)".format(display)
    if description:
        desc = " ".join(description.split())
    else:
        desc = (
            "Metadata-only scene, gallery and performer scraping for {} "
            "via a script scraper; no yt-dlp extractor.".format(host or display)
            if metadata_only else
            "Scene, gallery and performer metadata for {} via a script "
            "scraper.".format(host or display))
    metadata_lines = ["  description: {}".format(_yaml_quote(desc))]
    if index_url:
        metadata_lines.append("  index_url: {}".format(index_url))
    for kind, key in (("scene", "scene_urls"), ("performer", "performer_urls"),
                      ("gallery", "gallery_urls"), ("group", "group_urls"),
                      ("image", "image_urls")):
        values = patterns.get(kind) or []
        if values:
            metadata_lines.append("  {}:".format(key))
            for value in values:
                metadata_lines.append("  - {}".format(value))
    metadata_lines.append("  scrapes:")
    metadata_lines.append("  - {}".format(display))
    metadata_lines.append("  category: {}".format(category))
    metadata_lines.append("  trigger_words:")
    for word in trigger_words:
        metadata_lines.append("  - {}".format(word))
    metadata_lines.append("  preferred_phase: {}".format(preferred_phase))

    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None, microsecond=0)
    stamp = now.strftime("%Y%m%d.%H%M%S")
    date = now.strftime("%Y-%m-%d %H:%M:%S")
    digest = hashlib.sha256()
    for relative in files:
        digest.update((package_dir / relative).read_bytes())
    lines = [
        f"id: {package_id}",
        f"name: {_yaml_quote(name)}",
        "metadata:",
        *metadata_lines,
        f'version: "{stamp}"',
        f'date: "{date}"',
        f"content_hash: {digest.hexdigest()}",
        "requires: []",
        "source_repository: \"https://xeanalyth.github.io/xscrape/main/index.yml\"",
        "files:",
        *(f"- {relative}" for relative in files),
    ]
    (package_dir / "manifest").write_text("\n".join(lines) + "\n",
                                          encoding="utf-8")


def _update_site_family(config_path: Path, package_id: str, family: str) -> None:
    if not config_path.is_file():
        raise ValueError(f"packages config not found: {config_path}")
    lines = config_path.read_text(encoding="utf-8").splitlines()
    family_key = None
    in_families = False
    in_site_family = False
    site_start = None
    site_end = len(lines)
    for index, raw in enumerate(lines):
        stripped = raw.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            name = stripped[1:-1].strip()
            if in_families and name != "families":
                pass
            in_families = name == "families"
            if in_site_family and site_start is not None:
                site_end = index
            in_site_family = name == "site_family"
            if in_site_family:
                site_start = index
            continue
        if in_families and "=" in stripped and not stripped.startswith("#"):
            key, value = stripped.split("=", 1)
            if key.strip().strip("\"'") == family:
                family_key = value.split("#", 1)[0].strip().strip("\"'")
    if family_key is None and not in_families:
        family_key = family
    # Validate the family exists in the [families] table.
    families = {}
    current = None
    for raw in lines:
        stripped = raw.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            current = stripped[1:-1].strip()
            continue
        if current == "families" and "=" in stripped \
                and not stripped.startswith("#"):
            key, value = stripped.split("=", 1)
            families[key.strip().strip("\"'")] = value.split("#", 1)[
                0].strip().strip("\"'")
    if family not in families:
        raise ValueError(
            "unknown family {!r}; available: {}".format(
                family, ", ".join(sorted(families)) or "none"))
    family_id = str(families[family])
    if not family_id.startswith("_xscrape_"):
        family_id = "_xscrape_" + family_id
    family_directory = config_path.parents[1] / "scrapers" / family_id
    if not family_directory.is_dir():
        raise ValueError(
            "family directory does not exist: {}".format(family_directory))

    if site_start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines.extend(["[site_family]", ""])
        site_start = len(lines) - 2
        site_end = len(lines)
    entry_re = re.compile(r'^\s*["\']?' + re.escape(package_id)
                          + r'["\']?\s*=')
    replaced = False
    for index in range(site_start + 1, site_end):
        if entry_re.match(lines[index]):
            lines[index] = '"{}" = "{}"'.format(package_id, family)
            replaced = True
            break
    if not replaced:
        insert_at = site_end
        while insert_at > site_start + 1 and not lines[insert_at - 1].strip():
            insert_at -= 1
        lines.insert(insert_at, '"{}" = "{}"'.format(package_id, family))
    config_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _update_live_targets(path: Path, package_id: str,
                         target: Dict[str, Any]) -> None:
    if not target:
        return
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    section_re = re.compile(
        r"(?ms)^\[packages\." + re.escape(package_id) + r"\]\s*\n.*?(?=^\[|\Z)")
    lines = [f"[packages.{package_id}]"]
    for key in ("scene_url", "performer_url", "performer_name", "group_url",
                "gallery_url", "image_url", "ytdlp_url", "search_query"):
        value = target.get(key)
        if value:
            lines.append(f"{key} = {_toml_string(str(value))}")
    if target.get("skip_ytdlp"):
        lines.append("skip_ytdlp = true")
    block = "\n".join(lines) + "\n"
    if section_re.search(text):
        text = section_re.sub(lambda _: block, text, count=1)
        if not text.endswith("\n"):
            text += "\n"
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        if text and not text.endswith("\n\n"):
            text += "\n"
        text += block
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--id", required=True,
                        help="lowercase package id / directory name")
    parser.add_argument("--name", required=True,
                        help="site display name (without the (XS) suffix)")
    parser.add_argument("--host", action="append", default=[],
                        help="site host/domain; repeatable (defaults: URL patterns)")
    parser.add_argument("--scene-url", action="append", default=[],
                        help="scene URL pattern, for example site.com/video/")
    parser.add_argument("--performer-url", action="append", default=[])
    parser.add_argument("--gallery-url", action="append", default=[])
    parser.add_argument("--group-url", action="append", default=[])
    parser.add_argument("--image-url", action="append", default=[])
    parser.add_argument("--actions", help="comma-separated Stash actions to declare")
    parser.add_argument("--trigger-word", action="append", default=[],
                        help="explicit manifest trigger word (repeatable)")
    parser.add_argument("--category", choices=("studio", "network",
                                               "marketplace", "aggregator"),
                        default="aggregator",
                        help="manifest metadata.category (default: aggregator)")
    parser.add_argument("--preferred-phase", type=int, choices=(2, 3),
                        help="manifest metadata.preferred_phase "
                             "(default: 2 for studio/network, 3 otherwise)")
    parser.add_argument("--family", help="site family key from builder/packages.toml")
    parser.add_argument("--metadata-only", action="store_true",
                        help="document the package as metadata-only with no extractor")
    parser.add_argument("--description", help="manifest metadata.description")
    parser.add_argument("--index-url", help="manifest metadata.index_url")
    parser.add_argument("--ytdlp", action="store_true",
                        help="also scaffold a local yt-dlp extractor stub")
    parser.add_argument("--adopt-from",
                        help="community scraper path inspected for an adoption")
    parser.add_argument("--community-root", action="append", default=[],
                        type=Path, help="community scraper root to scan")
    parser.add_argument("--live-scene-url")
    parser.add_argument("--live-performer-url")
    parser.add_argument("--live-performer-name")
    parser.add_argument("--live-group-url")
    parser.add_argument("--live-gallery-url")
    parser.add_argument("--live-image-url")
    parser.add_argument("--live-search-query")
    parser.add_argument("--force", action="store_true",
                        help="overwrite an existing scaffolded package")
    parser.add_argument("--repo-root", type=Path, default=ROOT,
                        help=argparse.SUPPRESS)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = args.repo_root.resolve()
    package_id = args.id.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", package_id):
        print("error: --id must be a lowercase package directory name", file=sys.stderr)
        return 2
    display = " ".join(args.name.split())
    if display.endswith(" (XS)"):
        display = display[:-len(" (XS)")].strip()
    if not display:
        print("error: --name must not be empty", file=sys.stderr)
        return 2
    hosts = [normalize_host(host) for host in args.host]
    hosts = [host for host in hosts if host]

    patterns: Dict[str, List[str]] = {
        "scene": [normalize_pattern(value) for value in args.scene_url],
        "performer": [normalize_pattern(value) for value in args.performer_url],
        "gallery": [normalize_pattern(value) for value in args.gallery_url],
        "group": [normalize_pattern(value) for value in args.group_url],
        "image": [normalize_pattern(value) for value in args.image_url],
    }
    if hosts:
        if not patterns["scene"]:
            patterns["scene"] = [f"{hosts[0]}/scene/"]
        if not patterns["performer"]:
            patterns["performer"] = [f"{hosts[0]}/model/"]
    patterns = {
        kind: list(dict.fromkeys(value for value in values if value))
        for kind, values in patterns.items()
    }
    if not any(patterns.values()):
        print("error: provide --host or at least one URL pattern", file=sys.stderr)
        return 2

    if args.actions:
        actions = [item.strip() for item in re.split(r"[,\s]+", args.actions)
                   if item.strip()]
    else:
        actions = list(DEFAULT_ACTIONS)
        if patterns["group"] and "groupByURL" not in actions:
            actions.append("groupByURL")
        if patterns["image"]:
            actions.extend(["imageByURL", "imageByFragment"])
    unknown = [action for action in actions if action not in OPERATIONS]
    if unknown:
        print("error: unsupported actions: {}".format(", ".join(unknown)),
              file=sys.stderr)
        return 2
    if not actions:
        print("error: at least one action is required", file=sys.stderr)
        return 2
    # A gallery URL action falls back to the scene patterns when not provided.
    if not patterns.get("gallery") and patterns.get("scene"):
        patterns["gallery"] = list(patterns["scene"])
    for action in actions:
        kind = URL_ACTION_KIND.get(action)
        if kind and not patterns.get(kind):
            if kind in {"scene", "performer", "gallery"} and hosts:
                patterns[kind] = [f"{hosts[0]}/{kind}/"]
            else:
                print("error: action {} needs a --{}-url pattern".format(
                    action, kind), file=sys.stderr)
                return 2
    # Deduplicate while preserving the canonical operation order.
    actions = [action for action in OPERATIONS if action in set(actions)]

    package_dir = repo_root / "scrapers" / package_id
    if package_dir.exists() and not args.force:
        print("error: package already exists: {} (use --force to overwrite "
              "scaffolded files)".format(package_dir), file=sys.stderr)
        return 2
    if args.family:
        try:
            _update_site_family(repo_root / "builder" / "packages.toml",
                                package_id, args.family)
        except ValueError as error:
            print("error: {}".format(error), file=sys.stderr)
            return 2
    package_dir.mkdir(parents=True, exist_ok=True)

    expected_phase = 2 if args.category in ("studio", "network") else 3
    if args.preferred_phase is not None \
            and args.preferred_phase != expected_phase:
        print("error: category {} requires --preferred-phase {}".format(
            args.category, expected_phase), file=sys.stderr)
        return 2
    preferred_phase = (args.preferred_phase if args.preferred_phase is not None
                       else expected_phase)
    explicit_words = normalize_trigger_words(args.trigger_word)
    trigger_words = explicit_words or derive_trigger_words(display)

    community_roots = (
        [path.expanduser() for path in args.community_root]
        if args.community_root else community_check.default_roots(repo_root))
    matches = community_check.find_matches(
        names=[package_id, display], hosts=hosts, roots=community_roots)

    files = [f"{package_id}.yml", f"{package_id}_scraper.py"]
    yaml_text = _render_yaml(package_id, display, actions, patterns)
    script_text = _render_script(package_id, display, hosts[0] if hosts else "",
                                 actions)
    tests_text = _render_tests(package_id, actions, args.category,
                               preferred_phase, args.metadata_only)
    readme_text = _render_readme(
        package_id, display, hosts[0] if hosts else "", actions,
        metadata_only=args.metadata_only, adopt_from=args.adopt_from,
        matches=matches, scanned_roots=community_roots)
    (package_dir / f"{package_id}.yml").write_text(yaml_text, encoding="utf-8")
    script_path = package_dir / f"{package_id}_scraper.py"
    script_path.write_text(script_text, encoding="utf-8")
    script_path.chmod(0o755)
    tests_dir = package_dir / "tests"
    tests_dir.mkdir(exist_ok=True)
    (tests_dir / f"test_{package_id}_stash.py").write_text(
        tests_text, encoding="utf-8")
    if args.ytdlp:
        plugin_dir = package_dir / "yt_dlp_plugins" / "extractor"
        plugin_dir.mkdir(parents=True, exist_ok=True)
        (plugin_dir / f"{package_id}.py").write_text(
            _render_plugin(package_id, hosts[0] if hosts else ""),
            encoding="utf-8")
    if args.adopt_from:
        adopt_path = Path(args.adopt_from)
        if not adopt_path.exists():
            print("warning: --adopt-from path does not exist: {}".format(
                adopt_path), file=sys.stderr)
    (package_dir / "README.md").write_text(readme_text, encoding="utf-8")

    index_url = args.index_url
    if index_url is None and hosts:
        index_url = "https://{}/".format(hosts[0])
    _update_manifest(package_dir, package_id, display,
                     hosts[0] if hosts else "", patterns, args.metadata_only,
                     args.description, index_url, files, trigger_words,
                     args.category, preferred_phase)

    target: Dict[str, Any] = {
        "scene_url": args.live_scene_url,
        "performer_url": args.live_performer_url,
        "performer_name": args.live_performer_name,
        "group_url": args.live_group_url,
        "gallery_url": args.live_gallery_url,
        "image_url": args.live_image_url,
        "search_query": args.live_search_query,
        "skip_ytdlp": bool(args.metadata_only or not args.ytdlp),
    }
    _update_live_targets(repo_root / "builder" / "live_targets.toml", package_id,
                         target)

    if matches and not args.adopt_from:
        print("warning: potential community scraper(s) found:", file=sys.stderr)
        for match in matches:
            print("  {} ({})".format(
                match.candidate.path, "; ".join(match.reasons)),
                file=sys.stderr)
        print("  review the README Community check section and disable the "
              "community copy if adopting.", file=sys.stderr)
    print("created package: {}".format(package_dir))
    print("next steps:")
    print("  1. implement the TODO parser functions in {}".format(
        script_path.relative_to(repo_root)))
    print("  2. adjust URL patterns and record fixtures in tests/fixtures/")
    print("  3. add a CHANGELOG.md entry")
    print("  4. run: python3 builder/check_package.py {}".format(package_id))
    print("  5. run: python3 builder/bump_manifest_versions.py && "
          "python3 builder/build_feature_matrix.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

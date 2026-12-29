#!/usr/bin/env python3
"""Audit every installed xscrape scene scraper with partial titles.

For each package that advertises sceneByName/sceneByFragment/sceneByQueryFragment:

1. Pick one scene title long enough to split into partial queries. Prefer a
   library scene with a 4-10 word title, then the curated live target, then
   other library/README targets. Scrape it by URL through that scraper to get
   the scraper's canonical title.
2. Build partial variants of that title (head, middle, tail, short head) and
   run Stash's scene-name scrape for each variant.
3. Pass when a returned scene matches the canonical URL (or, failing that, the
   canonical title). Report WRONG when scenes come back but none match, EMPTY
   when nothing comes back, ERROR on scraper errors.

Read-only: it never writes to Stash. Results go under
``logs/partial-titles/<timestamp>/`` as JSONL and Markdown.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import math
import pathlib
import re
import sys
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "builder"))
import live_plugin_tests as L  # noqa: E402

SEARCH_QUERY = """
query($id: ID!, $q: String!) {
  scrapeSingleScene(source: {scraper_id: $id}, input: {query: $q}) {
    title
    code
    urls
  }
}
"""

FRAGMENT_QUERY = """
query($id: ID!, $q: String!) {
  scrapeSingleScene(source: {scraper_id: $id},
                    input: {scene_input: {title: $q}}) {
    title
    code
    urls
  }
}
"""

URL_QUERY = """
query($id: ID!, $url: String!) {
  scrapeSingleScene(source: {scraper_id: $id},
                    input: {scene_input: {urls: [$url]}}) {
    title
    code
    urls
  }
}
"""

LIBRARY_SCENES_QUERY = """
query($pattern: String!) {
  findScenes(
    filter: {per_page: 100}
    scene_filter: {url: {value: $pattern, modifier: INCLUDES}}
  ) {
    scenes { id title urls }
  }
}
"""

SEARCH_ACTIONS = {"sceneByName", "sceneByFragment", "sceneByQueryFragment"}
NAME_SEARCH_ACTIONS = {"sceneByName", "sceneByQueryFragment"}


def norm_url(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    host = (parts.hostname or "").casefold()
    if host.startswith("www."):
        host = host[4:]
    path = urllib.parse.unquote(parts.path).rstrip("/").casefold()
    return host + path


def norm_title(value: str) -> str:
    return " ".join(re.sub(r"[\W_]+", " ", str(value or "").casefold()).split())


def word_count(value: str) -> int:
    return len(str(value or "").split())


def title_score(value: str) -> Tuple[int, int]:
    """Prefer a distinctive title with enough words for four fragments."""
    words = word_count(value)
    if 4 <= words <= 9:
        tier = 0
    elif 4 <= words <= 14:
        tier = 1
    elif words >= 4:
        tier = 2
    else:
        tier = 3
    return tier, abs(words - 7)


def variants(title: str) -> List[str]:
    words = title.split()
    n = len(words)
    if n < 4:
        return []
    size = max(2, math.ceil(n * 0.6))
    if size >= n:
        size = n - 1
    start = max(0, (n - size) // 2)
    short_size = max(2, min(3, size - 1))
    out: List[str] = []
    for part in (
            words[:size],
            words[start:start + size],
            words[-size:],
            words[:short_size],
    ):
        text = " ".join(part)
        if (text and text != title
                and norm_title(text) != norm_title(title)
                and text not in out):
            out.append(text)
    return out


def search(graphql: str, installed_id: str, query: str, timeout: float,
           mode: str = "name"):
    started = time.monotonic()
    graphql_query = SEARCH_QUERY if mode == "name" else FRAGMENT_QUERY
    result = L.graphql(graphql, graphql_query,
                       {"id": installed_id, "q": query}, timeout)
    elapsed = round(time.monotonic() - started, 2)
    scenes = (result.get("data") or {}).get("scrapeSingleScene") or []
    scenes = [s for s in scenes if isinstance(s, dict)
              and (s.get("title") or s.get("urls") or s.get("code"))]
    errors = result.get("errors") or []
    return scenes, (errors[0].get("message") if errors else ""), elapsed


def scrape_url(graphql: str, installed_id: str, url: str, timeout: float):
    started = time.monotonic()
    result = L.graphql(graphql, URL_QUERY,
                       {"id": installed_id, "url": url}, timeout)
    elapsed = round(time.monotonic() - started, 2)
    scenes = (result.get("data") or {}).get("scrapeSingleScene") or []
    scene = next((s for s in scenes if isinstance(s, dict) and
                  (s.get("title") or s.get("urls"))), None)
    errors = result.get("errors") or []
    return scene, (errors[0].get("message") if errors else ""), elapsed


def matches(scene: dict, target_url: str, target_title: str) -> bool:
    wanted_url = norm_url(target_url)
    for url in scene.get("urls") or []:
        if wanted_url and norm_url(url) == wanted_url:
            return True
    return bool(target_title
                and norm_title(scene.get("title")) == norm_title(target_title))


def library_candidates(package: Dict[str, Any], graphql: str,
                       timeout: float, limit: int = 6) -> List[Tuple[str, str]]:
    """Return (url, stored title) candidates from the Stash library."""
    found: Dict[str, str] = {}
    good = 0
    for index, pattern in enumerate(package.get("scene_patterns") or []):
        if not pattern or index >= 20:
            continue
        result = L.graphql(graphql, LIBRARY_SCENES_QUERY,
                           {"pattern": pattern}, timeout)
        if result.get("errors"):
            continue
        scenes = ((result.get("data") or {}).get("findScenes") or {}).get(
            "scenes") or []
        for scene in scenes:
            title = str(scene.get("title") or "").strip()
            for url in scene.get("urls") or []:
                url = L.clean_url(str(url))
                if (L.looks_like_content_url(url, pattern)
                        and not L.is_placeholder_url(url)
                        and L.is_public_url(url) and not L.is_asset_url(url)):
                    if url not in found:
                        found[url] = title
                        if title_score(title)[0] == 0:
                            good += 1
            if good >= limit * 2:
                break
        if good >= limit * 2:
            break
    ordered = sorted(found.items(),
                     key=lambda item: (title_score(item[1]), item[1], item[0]))
    return ordered[:limit]


def scene_candidates(package: Dict[str, Any], overrides: Dict[str, Any],
                     graphql: str, timeout: float):
    """Yield candidate scene URLs for a package, best title first."""
    seen = set()

    def fresh(url: Optional[str]) -> bool:
        if not url or url in seen:
            return False
        seen.add(url)
        return True

    # Try the curated override first (it is the known-good live target), then
    # library scenes sorted by how well their stored title splits into
    # fragments, then README/test URLs.
    override = overrides.get("scene_url")
    if fresh(override):
        yield override, ""
    for url, title in library_candidates(package, graphql, timeout):
        if fresh(url):
            yield url, title
    candidates = L.target_candidates(package["directory"])
    for pattern in package.get("scene_patterns") or []:
        for url in L.matching_candidates(pattern, candidates):
            if fresh(url):
                yield url, ""


def search_seed_queries(package: Dict[str, Any],
                        overrides: Dict[str, Any]) -> List[str]:
    """Seed queries for finding a split-friendly scene title via search."""
    seeds: List[str] = []

    def add(value: Any) -> None:
        text = str(value or "").strip()
        if text and text not in seeds:
            seeds.append(text)

    add(overrides.get("search_query"))
    add("the")
    name = str(package.get("name") or "").split(" (", 1)[0]
    add(name)
    add("sex")
    return seeds


def find_search_title(package: Dict[str, Any], overrides: Dict[str, Any],
                      installed_id: str, graphql: str, timeout: float,
                      mode: str) -> Optional[dict]:
    """Find a scene with a split-friendly title from the scraper's own search."""
    if mode != "name":
        return None
    for seed in search_seed_queries(package, overrides)[:3]:
        scenes, _error, _secs = search(
            graphql, installed_id, seed, timeout, mode)
        candidates = [
            scene for scene in scenes
            if word_count(str(scene.get("title") or "")) >= 4
        ]
        if candidates:
            candidates.sort(
                key=lambda scene: title_score(str(scene.get("title") or "")))
            return candidates[0]
    return None


def audit(package: Dict[str, Any], overrides: Dict[str, Any],
          installed_id: str, graphql: str, timeout: float) -> Dict[str, Any]:
    actions = set(package["actions"])
    search_mode = "name" if "sceneByName" in actions else "fragment"
    out: Dict[str, Any] = {
        "package": package["id"],
        "scraper_id": installed_id,
        "actions": sorted(SEARCH_ACTIONS & actions),
        "search_mode": search_mode,
        "target_url": None,
        "target_title": None,
        "seed": None,
        "variants": [],
    }
    fallback_scene: Optional[dict] = None
    fallback_url: Optional[str] = None
    fallback_error = ""
    tried = 0
    for url, _stored_title in scene_candidates(
            package, overrides, graphql, timeout):
        if tried >= 4:
            break
        tried += 1
        scene, error, _secs = scrape_url(
            graphql, installed_id, url, timeout)
        if not scene:
            if error and not fallback_error:
                fallback_error = error
            continue
        title = str(scene.get("title") or "").strip()
        if fallback_scene is None:
            fallback_scene = scene
            fallback_url = url
        if word_count(title) >= 4:
            out["target_url"] = (scene.get("urls") or [url])[0]
            out["target_title"] = title
            out["seed"] = "url"
            break
    if not out["target_title"] and not overrides.get("known_issue_stash"):
        found = find_search_title(
            package, overrides, installed_id, graphql, timeout, search_mode)
        if found:
            out["target_url"] = (found.get("urls") or [None])[0]
            out["target_title"] = str(found.get("title") or "").strip()
            out["seed"] = "search"
    if not out["target_title"] and fallback_scene is not None:
        out["target_url"] = (fallback_scene.get("urls") or [fallback_url])[0]
        out["target_title"] = str(fallback_scene.get("title") or "").strip()
        out["seed"] = "url-short"
    if not out["target_title"] and overrides.get("search_query"):
        out["target_title"] = str(overrides["search_query"])
        out["seed"] = "override-title"
    if fallback_error and not out["target_url"]:
        out["url_error"] = fallback_error
    if not out["target_title"]:
        out["status"] = "NO_TARGET"
        return out
    title = out["target_title"]
    variant_list = variants(title)
    if not variant_list:
        out["status"] = "TOO_SHORT"
        return out
    statuses = []
    for variant in variant_list:
        scenes, error, secs = search(
            graphql, installed_id, variant, timeout, search_mode)
        hit = any(matches(s, out["target_url"], title) for s in scenes)
        record = {
            "variant": variant,
            "status": "PASS" if hit else ("EMPTY" if not scenes else "WRONG"),
            "seconds": secs,
            "error": error,
            "results": len(scenes),
            "top": None,
        }
        if scenes:
            top = scenes[0]
            record["top"] = {
                "title": top.get("title"),
                "urls": top.get("urls"),
                "match": matches(top, out["target_url"], title),
            }
        if not hit and error:
            record["status"] = "ERROR"
        out["variants"].append(record)
        statuses.append(record["status"])
    if all(s == "PASS" for s in statuses):
        out["status"] = "PASS"
    elif any(s == "PASS" for s in statuses):
        out["status"] = "PARTIAL"
    elif all(s in ("EMPTY", "ERROR") for s in statuses):
        out["status"] = "NO_RESULTS"
    else:
        out["status"] = "WRONG"
    return out


def matrix_value(status: Optional[str]) -> Optional[bool]:
    if status == "PASS":
        return True
    if status in {"PARTIAL", "WRONG", "NO_RESULTS"}:
        return False
    return None


def write_output(output: pathlib.Path, results: List[Dict[str, Any]],
                 stamp: str) -> Dict[str, int]:
    results.sort(key=lambda item: item.get("package", ""))
    with (output / "results.jsonl").open("w", encoding="utf-8") as handle:
        for result in results:
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
    matrix = {
        result["package"]: matrix_value(result.get("status"))
        for result in results
    }
    (output / "matrix.json").write_text(
        json.dumps(matrix, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")

    counts: Dict[str, int] = {}
    for result in results:
        status = result.get("status", "UNKNOWN")
        counts[status] = counts.get(status, 0) + 1
    lines = [f"# Partial-title audit {stamp}", "",
             f"Scrapers: {len(results)}", ""]
    for status, count in sorted(counts.items()):
        lines.append(f"- {status}: {count}")
    lines.append("")
    lines.append("| Package | Status | Seed | Target title | Variants |")
    lines.append("| --- | --- | --- | --- | --- |")
    for result in results:
        marks = " ".join(
            f"{v['variant'][:24]}={v['status']}"
            for v in result.get("variants", []))
        lines.append(
            f"| {result['package']} | {result.get('status')} | "
            f"{result.get('seed', '-')} | "
            f"{(result.get('target_title') or '-')[:60]} | {marks} |")
    lines.append("")
    details = []
    for result in results:
        if result.get("status") in ("PASS", "TOO_SHORT"):
            continue
        details.append(f"## {result['package']} ({result.get('status')})")
        details.append(f"Scraper: `{result.get('scraper_id')}`  "
                       f"URL: {result.get('target_url')}")
        details.append(f"Title: {result.get('target_title')}")
        if result.get("url_error"):
            details.append(f"URL error: {result['url_error']}")
        for variant in result.get("variants", []):
            details.append(
                f"- `{variant['variant']}` -> {variant['status']} "
                f"({variant['results']} result(s), {variant['seconds']}s)")
            if variant.get("top"):
                details.append(f"    top: {variant['top']['title']}")
            if variant.get("error"):
                details.append(f"    error: {variant['error']}")
        details.append("")
    lines.extend(details)
    (output / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", action="append", default=[])
    parser.add_argument("--concurrency", type=int, default=6)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--graphql", default=L.DEFAULT_GRAPHQL)
    parser.add_argument("--output", default=None)
    args = parser.parse_args()

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    output = pathlib.Path(
        args.output or (ROOT / "logs" / "partial-titles" / stamp))
    output.mkdir(parents=True, exist_ok=True)

    packages = L.discover_packages()
    overrides_all = L.load_targets(ROOT / "builder" / "live_targets.toml")
    overrides = overrides_all.get("packages") or {}
    installed = L.installed_scrapers(args.graphql, 30)

    jobs = []
    for pid, package in sorted(packages.items()):
        actions = set(package["actions"])
        if not (NAME_SEARCH_ACTIONS & actions):
            continue
        if "sceneByName" not in actions and "sceneByQueryFragment" not in actions:
            continue
        if args.package and pid not in args.package and \
                package.get("parent") not in args.package:
            continue
        installed_id = L.find_installed(package, installed)
        if not installed_id:
            continue
        pkg_overrides = overrides.get(pid) or overrides.get(
            package["directory"].name) or {}
        if pkg_overrides.get("enabled") is False:
            continue
        jobs.append((pid, package, installed_id, pkg_overrides))

    print(f"{len(jobs)} scene scrapers with title search", flush=True)
    results = []
    done = 0
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=max(1, args.concurrency)) as pool:
        futures = {}
        for pid, package, installed_id, pkg_overrides in jobs:
            timeout = float(pkg_overrides.get("stash_timeout") or args.timeout)
            futures[pool.submit(
                audit, package, pkg_overrides, installed_id,
                args.graphql, timeout)] = pid
        for future in concurrent.futures.as_completed(futures):
            pid = futures[future]
            try:
                result = future.result()
            except Exception as exc:  # pragma: no cover
                result = {"package": pid, "status": "CRASH",
                          "error": repr(exc)}
            done += 1
            results.append(result)
            print(f"[{done}/{len(jobs)}] {pid}: {result.get('status')}",
                  flush=True)

    counts = write_output(output, results, stamp)
    print(f"wrote {output}", flush=True)
    print(json.dumps(counts, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

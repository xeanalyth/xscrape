# SPDX-License-Identifier: AGPL-3.0-or-later
"""Site-specific rules for the xscrape Aylo family.

The module intentionally avoids importing Stash, ``py_common`` or the
community ``AyloAPI`` helper at import time.  That keeps the post-processing
rules testable in isolation; the shared runtime in ``xscrape_aylo`` loads the
AyloAPI helper and passes its results through these functions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple


def dig(obj: Any, *keys: Any, default: Any = None) -> Any:
    """Read a nested value, returning ``default`` when a key is missing."""
    current = obj
    for key in keys:
        if isinstance(current, dict):
            if key not in current:
                return default
            current = current[key]
        elif isinstance(current, (list, tuple)) and isinstance(key, int):
            if key < 0 or key >= len(current):
                return default
            current = current[key]
        else:
            return default
    return current


def replace_all(obj: Any, key: str, replacement: Callable[[Any], Any]) -> Any:
    """Recursively replace every value stored under ``key``."""
    if not isinstance(obj, dict):
        return obj
    result = {}
    for item_key, value in obj.items():
        if item_key == key:
            if isinstance(value, list):
                result[item_key] = [replacement(item) for item in value]
            else:
                result[item_key] = replacement(value)
        elif isinstance(value, dict):
            result[item_key] = replace_all(value, key, replacement)
        elif isinstance(value, list):
            result[item_key] = [replace_all(item, key, replacement)
                                for item in value]
        else:
            result[item_key] = value
    return result


def replace_at(obj: Any, *path: str,
               replacement: Callable[[Any], Any]) -> Any:
    """Replace a value at a nested path, leaving the object unchanged if the
    path does not exist."""
    def inner(current: Any, *keys: str) -> Any:
        if not keys or not isinstance(current, dict) or keys[0] not in current:
            return current
        key = keys[0]
        if len(keys) == 1:
            value = current[key]
            if isinstance(value, list):
                return {**current, key: [replacement(item) for item in value]}
            return {**current, key: replacement(value)}
        return {**current, key: inner(current[key], *keys[1:])}
    return inner(obj, *path)


def _identity(value: Any, *_: Any) -> Any:
    return value


def _slugify(value: str) -> str:
    """Lodash-style slug, with a dependency-free fallback.

    AyloAPI ships the exact slugger used for canonical Aylo URLs.  At runtime
    it is available, but tests and tooling can import this module without it.
    """
    try:
        from AyloAPI.slugger import slugify as aylo_slugify
    except Exception:
        text = re.sub(r"['\u2019]", "", str(value or ""))
        return "-".join(re.findall(r"[a-z0-9]+", text.lower()))
    return aylo_slugify(value)


def _head(url: str, allow_redirects: bool = False):
    try:
        import requests
    except Exception:  # pragma: no cover - requests ships with Stash
        return None
    try:
        return requests.head(url, timeout=15, allow_redirects=allow_redirects)
    except Exception:
        return None


## BangBros

_BANGBROS_STUDIOS = {
    "AvaSpice": "Ava Spice",
    "Can He Score": "Can He Score?",
    "MomIsHorny": "Mom Is Horny",
    "Dad's Love Porn": "Dads Love Porn",
}
_BANGBROS_DOMAINS = {
    "Sex Selector": "www.sexselector.com",
    "Virtual Porn": "virtualporn.com",
}


def _rename_bangbros_studio(name: str) -> str:
    return _BANGBROS_STUDIOS.get(name, name)


def bangbros_prepare_url(url: str) -> str:
    """Follow BangBros' /video -> /scene redirect before extracting the id."""
    if not url or "/video" not in url:
        return url
    response = _head(url)
    if response is not None:
        location = response.headers.get("Location") or response.headers.get(
            "location")
        if location and not location.endswith("404"):
            return location
    return url


def bangbros_postprocess(obj: Any, _api: Any) -> Any:
    domain = _BANGBROS_DOMAINS.get(dig(obj, "studio", "name"), "bangbros.com")

    def fix_url(value: str) -> str:
        if domain == "www.sexselector.com":
            return value.replace("www.bangbros.com", domain)
        return value.replace("/scene/", "/video/").replace(
            "www.bangbros.com", domain)

    fixed = replace_all(obj, "urls", fix_url)
    return replace_at(fixed, "studio", "name",
                      replacement=_rename_bangbros_studio)


## Brazzers

_BRAZZERS_STUDIOS = {
    "JugFuckers": "Jug Fuckers",
    "Shes Gonna Squirt": "She's Gonna Squirt",
    "zzvr": "Brazzers VR",
}


def _rename_brazzers_studio(name: str) -> str:
    return _BRAZZERS_STUDIOS.get(name, name)


def brazzers_postprocess(obj: Any, api: Any) -> Any:
    domain = "brazzersvr.com" if dig(api, "isVR") else "brazzers.com"
    fixed = replace_all(
        obj,
        "urls",
        lambda value: value.replace("/scene/", "/video/")
        .replace("/model/", "/pornstar/")
        .replace("brazzers.com", domain),
    )
    fixed = replace_at(fixed, "studio", "name",
                       replacement=_rename_brazzers_studio)
    if any(tag.get("name") == "Brazzers Live"
           for tag in dig(obj, "tags", default=[]) or []):
        fixed = replace_at(fixed, "studio", "name",
                           replacement=lambda _: "Brazzers Live")
    return fixed


## Czech Hunter / BigStr

def czechhunter_postprocess(obj: Any, _api: Any) -> Any:
    replacement = {
        "Czech Hunter": "czechhunter.com",
        "Debt Dandy": "debtdandy.com",
        "Dirty Scout": "dirtyscout.com",
    }.get(dig(obj, "studio", "name"), "bigstr.com")
    return replace_all(obj, "urls",
                       lambda value: value.replace("bigstr.com", replacement))


## Gay Wire

_GAYWIRE_STUDIOS = {
    "Its Gonna Hurt": "It's Gonna Hurt",
    "Poundhisass": "Pound His Ass",
}


def _rename_gaywire_studio(name: str) -> str:
    return _GAYWIRE_STUDIOS.get(name, name)


def gaywire_prepare_url(url: str) -> str:
    if not url or "/h1/video" not in url:
        return url
    response = _head(url)
    if response is not None:
        location = response.headers.get("location") or response.headers.get(
            "Location")
        if location and not location.endswith("404"):
            return location
    return url


def gaywire_postprocess(obj: Any, _api: Any) -> Any:
    if obj is None:
        return None
    domain = ("www.guyselector.com"
              if dig(obj, "studio", "name") == "Guy Selector"
              else "gaywire.com")
    fixed = replace_all(obj, "urls",
                        lambda value: value.replace(
                            "www.bangbros.com", domain))
    fixed = replace_at(fixed, "studio", "name",
                       replacement=_rename_gaywire_studio)
    return replace_at(fixed, "studio", "parent", "name",
                      replacement=lambda _: "Gay Wire")


## LetsDoeIt

_LETSDOEIT_STUDIOS = {"Lets Doe It": "LetsDoeIt"}


def _rename_letsdoeit_studio(studio: Any) -> Any:
    if not isinstance(studio, dict):
        return studio
    renamed = dict(studio)
    name = str(studio.get("name") or "")
    if name:
        renamed["name"] = _LETSDOEIT_STUDIOS.get(name, name)
    if isinstance(studio.get("parent"), dict):
        renamed["parent"] = _rename_letsdoeit_studio(studio["parent"])
    return renamed


def letsdoeit_prepare_url(url: str) -> str:
    if not url or "doegirls.com" not in url:
        return url
    if "/scene/" in url:
        return re.sub(r"^https?://(www\.)?doegirls\.com",
                      "https://www.letsdoeit.com", url)
    response = _head(url, allow_redirects=True)
    if response is None:
        return url
    redirect = response.url or ""
    if not redirect or redirect.rstrip("/").endswith("404"):
        return url
    return redirect if redirect.endswith("/") else redirect + "/"


def letsdoeit_postprocess(obj: Any, _api: Any) -> Any:
    return replace_all(obj, "studio", _rename_letsdoeit_studio)


## Mofos

_MOFOS_STUDIOS = {
    "lpi": "Let's Post It",
    "Lets Try Anal": "Let's Try Anal",
}


def _rename_mofos_studio(name: str) -> str:
    return _MOFOS_STUDIOS.get(name, name)


def mofos_postprocess(obj: Any, _api: Any) -> Any:
    fixed = replace_at(obj, "studio", "name",
                       replacement=_rename_mofos_studio)
    domain = ("iknowthatgirl.com"
              if dig(fixed, "studio", "name") == "I Know That Girl"
              else "mofos.com")
    return replace_all(fixed, "urls",
                       lambda value: value.replace("mofos.com", domain))


## Reality Kings

_REALITYKINGS_STUDIOS = {"rks": "RK Shorts"}


def _rename_realitykings_studio(name: str) -> str:
    return _REALITYKINGS_STUDIOS.get(name, name)


def realitykings_postprocess(obj: Any, _api: Any) -> Any:
    fixed = replace_at(obj, "studio", "name",
                       replacement=_rename_realitykings_studio)
    domain = ("lookathernow.com"
              if dig(fixed, "studio", "name") == "Look At Her Now"
              else "realitykings.com")
    return replace_all(fixed, "urls",
                       lambda value: value.replace("realitykings.com", domain))


## MyPervyFamily and TouchMyWife (LeviProductions white-labels)

_MYPERVYFAMILY_SITE = "https://www.mypervyfamily.com"
_TOUCHMYWIFE_SITE = "https://www.touchmywife.com"


def _resolve_legacy_scene(url: str) -> str:
    if "mypervyfamily.com/en/video/" not in url and \
            "touchmywife.com/en/video/" not in url:
        return url
    response = _head(url, allow_redirects=True)
    if response is None:
        return url
    return response.url or url


def _prepare_legacy_scene_url(url: str) -> str:
    return _resolve_legacy_scene(url)


def _prepare_legacy_scene_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(fragment, dict):
        return fragment
    urls = fragment.get("urls")
    if not urls:
        return fragment
    return {**fragment, "urls": [_resolve_legacy_scene(str(url))
                                 for url in urls]}


def _levi_postprocess(site: str) -> Callable[[Any, Any], Any]:
    def postprocess(obj: Any, api: Any) -> Any:
        fixed = obj
        studio = fixed.get("studio") if isinstance(fixed, dict) else None
        if isinstance(studio, dict):
            fixed = {
                **fixed,
                "studio": {
                    **studio,
                    "parent": {"name": "Manipulative Media"},
                },
            }
        fixed = replace_all(
            fixed,
            "urls",
            lambda value: value.replace(
                "https://www.leviproductions.com", site),
        )
        if isinstance(api, dict) and api.get("id") and api.get("title"):
            fixed["urls"] = [
                f"{site}/video/{api['id']}/{_slugify(api['title'])}"]
        return fixed
    return postprocess


_mypervyfamily_postprocess = _levi_postprocess(_MYPERVYFAMILY_SITE)
_touchmywife_postprocess = _levi_postprocess(_TOUCHMYWIFE_SITE)


def _levi_performer_postprocess(site: str) -> Callable[[Any, Any], Any]:
    def postprocess(obj: Any, api: Any) -> Any:
        if isinstance(api, dict) and api.get("id") and api.get("name"):
            obj["urls"] = [
                f"{site}/model/{api['id']}/{_slugify(api['name'])}"]
        return obj
    return postprocess


_mypervyfamily_performer = _levi_performer_postprocess(_MYPERVYFAMILY_SITE)
_touchmywife_performer = _levi_performer_postprocess(_TOUCHMYWIFE_SITE)


## Why Not Bi

def whynotbi_postprocess(obj: Any, _api: Any) -> Any:
    # The API names the parent "WhyNotBy"; flatten to the site's own name.
    return replace_at(obj, "studio",
                      replacement=lambda _: {"name": "Why Not Bi"})


def is_whynotbi(obj: Any) -> bool:
    # The whynotbi token also searches a few Men releases.
    urls = (obj or {}).get("urls") or []
    return any("whynotbi.com/" in str(url) for url in urls)


@dataclass(frozen=True)
class SiteConfig:
    key: str
    name: str
    domains: Tuple[str, ...]
    postprocess: Callable[[Any, Any], Any] = _identity
    prepare_url: Callable[[str], str] = _identity
    prepare_fragment: Callable[[Dict[str, Any]], Dict[str, Any]] = _identity
    accept: Optional[Callable[[Any], bool]] = None
    group: bool = False


SITES: Dict[str, SiteConfig] = {
    "bangbros": SiteConfig(
        key="bangbros",
        name="BangBros",
        domains=("bangbros", "sexselector", "virtualporn"),
        postprocess=bangbros_postprocess,
        prepare_url=bangbros_prepare_url,
        prepare_fragment=lambda fragment: {
            **fragment,
            "urls": [bangbros_prepare_url(str(url))
                     for url in fragment.get("urls") or []],
        },
        group=True,
    ),
    "brazzers": SiteConfig(
        key="brazzers",
        name="Brazzers",
        domains=("brazzersnetwork", "brazzersvr"),
        postprocess=brazzers_postprocess,
        group=True,
    ),
    "czechhunter": SiteConfig(
        key="czechhunter",
        name="Czech Hunter",
        domains=("czechhunter", "debtdandy", "dirtyscout"),
        postprocess=czechhunter_postprocess,
        group=True,
    ),
    "gaywire": SiteConfig(
        key="gaywire",
        name="Gay Wire",
        domains=("gaywire", "guyselector"),
        postprocess=gaywire_postprocess,
        prepare_url=gaywire_prepare_url,
        prepare_fragment=lambda fragment: {
            **fragment,
            "urls": [gaywire_prepare_url(str(url))
                     for url in fragment.get("urls") or []],
        },
        group=True,
    ),
    "letsdoeit": SiteConfig(
        key="letsdoeit",
        name="LetsDoeIt",
        domains=("letsdoeit",),
        postprocess=letsdoeit_postprocess,
        prepare_url=letsdoeit_prepare_url,
        prepare_fragment=lambda fragment: {
            **fragment,
            "urls": [letsdoeit_prepare_url(str(url))
                     for url in fragment.get("urls") or []],
        },
        group=True,
    ),
    "mofos": SiteConfig(
        key="mofos",
        name="Mofos",
        domains=("mofos",),
        postprocess=mofos_postprocess,
        group=True,
    ),
    "mypervyfamily": SiteConfig(
        key="mypervyfamily",
        name="MyPervyFamily",
        domains=("mypervyfamily",),
        postprocess=_mypervyfamily_postprocess,
        prepare_url=_prepare_legacy_scene_url,
        prepare_fragment=_prepare_legacy_scene_fragment,
    ),
    "realitykings": SiteConfig(
        key="realitykings",
        name="Reality Kings",
        domains=("realitykings", "lookathernow"),
        postprocess=realitykings_postprocess,
    ),
    "touchmywife": SiteConfig(
        key="touchmywife",
        name="TouchMyWife",
        domains=("touchmywife",),
        postprocess=_touchmywife_postprocess,
        prepare_url=_prepare_legacy_scene_url,
        prepare_fragment=_prepare_legacy_scene_fragment,
    ),
    "whynotbi": SiteConfig(
        key="whynotbi",
        name="Why Not Bi",
        domains=("whynotbi",),
        postprocess=whynotbi_postprocess,
        accept=is_whynotbi,
    ),
}


def get_site(key: str) -> SiteConfig:
    try:
        return SITES[key]
    except KeyError as error:
        raise KeyError(f"unknown Aylo site {key!r}") from error

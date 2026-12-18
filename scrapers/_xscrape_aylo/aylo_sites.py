# SPDX-License-Identifier: AGPL-3.0-or-later
"""Site-specific rules for the xscrape Aylo family.

The module intentionally avoids Stash and network imports at load time.  That
keeps the post-processing rules testable in isolation; the shared runtime in
``xscrape_aylo`` passes API results through these functions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import urlparse

import aylo_http as _http
from aylo_util import dig, replace_all, replace_at, slugify as _slugify


def _identity(value: Any, *_: Any) -> Any:
    return value


def _head(url: str, allow_redirects: bool = False):
    host = urlparse(str(url or "")).netloc.lower().split(".")
    site_key = host[-2] if len(host) > 1 else None
    return _http.head(
        url, allow_redirects=allow_redirects, site_key=site_key)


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


## SexyHub

def _sexyhub_alias(url: str) -> str:
    """Map a challenge-gated sexyhub.com URL to the shared Dane Jones token."""
    return re.sub(r"^(https?://)(?:www\.)?sexyhub\.com", r"\1www.danejones.com",
                  str(url or ""))


def sexyhub_prepare_url(url: str) -> str:
    return _sexyhub_alias(url)


def sexyhub_prepare_fragment(fragment: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(fragment, dict):
        return fragment
    urls = fragment.get("urls")
    if not urls:
        return fragment
    return {**fragment, "urls": [_sexyhub_alias(str(url)) for url in urls]}


def sexyhub_postprocess(obj: Any, _api: Any) -> Any:
    studio = dig(obj, "studio", "name")
    if studio == "Dane Jones":
        replacement = "danejones.com"
    elif studio == "Lesbea":
        replacement = "lesbea.com"
    else:
        replacement = "sexyhub.com"

    # SexyHub performer URLs use /modelprofile/ instead of the standard
    # /model/, and some studios on the network have their own domain. Rewrite
    # every network host so a Dane Jones or Lesbea token result lands on the
    # domain of the studio it actually belongs to.
    def fix_url(value: str) -> str:
        fixed = value.replace("/model/", "/modelprofile/")
        for host in ("sexyhub.com", "danejones.com", "lesbea.com"):
            fixed = fixed.replace(host, replacement)
        return fixed

    fixed = replace_all(obj, "urls", fix_url)
    return replace_at(
        fixed,
        "studio",
        "parent",
        "name",
        replacement=lambda name: "Sexy Hub" if name == "SexyHub" else name,
    )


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
    # Domains accepted when reading a fragment URL.  Defaults to ``domains``
    # when empty, and lets a site accept URLs on a brand domain it does not
    # need to search with its API token.
    url_domains: Tuple[str, ...] = ()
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
        url_domains=("bangbros", "sexselector", "virtualporn", "bangusa"),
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
        url_domains=("brazzers", "brazzersnetwork", "brazzersvr"),
        postprocess=brazzers_postprocess,
        group=True,
    ),
    "czechhunter": SiteConfig(
        key="czechhunter",
        name="Czech Hunter",
        domains=("czechhunter", "debtdandy", "dirtyscout"),
        url_domains=("czechhunter", "bigstr", "debtdandy", "dirtyscout"),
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
        url_domains=("letsdoeit", "doegirls"),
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
        url_domains=("mofos", "iknowthatgirl"),
        postprocess=mofos_postprocess,
        group=True,
    ),
    "mypervyfamily": SiteConfig(
        key="mypervyfamily",
        name="MyPervyFamily",
        domains=("mypervyfamily",),
        url_domains=("mypervyfamily", "leviproductions"),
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
        url_domains=("touchmywife", "leviproductions"),
        postprocess=_touchmywife_postprocess,
        prepare_url=_prepare_legacy_scene_url,
        prepare_fragment=_prepare_legacy_scene_fragment,
    ),
    "sexyhub": SiteConfig(
        key="sexyhub",
        name="SexyHub",
        # sexyhub.com is challenge-gated, so search with the studio tokens.
        domains=("danejones", "lesbea"),
        url_domains=("sexyhub", "danejones", "lesbea"),
        postprocess=sexyhub_postprocess,
        prepare_url=sexyhub_prepare_url,
        prepare_fragment=sexyhub_prepare_fragment,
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

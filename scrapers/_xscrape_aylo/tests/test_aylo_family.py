"""Tests for the shared Aylo site rules."""

import hashlib
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SPEC = importlib.util.spec_from_file_location(
    "aylo_sites", ROOT / "aylo_sites.py")
aylo_sites = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = aylo_sites
SPEC.loader.exec_module(aylo_sites)


def scene(**overrides):
    data = {
        "title": "A Scene",
        "urls": ["https://www.example.com/scene/123/a-scene"],
        "studio": {"name": "Example"},
        "tags": [],
    }
    data.update(overrides)
    return data


def test_all_requested_sites_are_configured():
    expected = {
        "bangbros", "brazzers", "czechhunter", "gaywire", "letsdoeit",
        "mofos", "mypervyfamily", "realitykings", "sexyhub", "touchmywife",
        "whynotbi",
    }
    assert set(aylo_sites.SITES) == expected


def test_bangbros_rewrites_scene_and_studio():
    result = aylo_sites.bangbros_postprocess(
        scene(urls=["https://www.bangbros.com/scene/1/x"],
              studio={"name": "MomIsHorny"}),
        {},
    )
    assert result["urls"] == ["https://bangbros.com/video/1/x"]
    assert result["studio"]["name"] == "Mom Is Horny"


def test_bangbros_keeps_sex_selector_host():
    result = aylo_sites.bangbros_postprocess(
        scene(urls=["https://www.bangbros.com/scene/1/x"],
              studio={"name": "Sex Selector"}),
        {},
    )
    assert result["urls"] == ["https://www.sexselector.com/scene/1/x"]


def test_brazzers_uses_video_and_pornstar_paths():
    result = aylo_sites.brazzers_postprocess(
        scene(urls=["https://www.brazzers.com/scene/1/x",
                    "https://www.brazzers.com/model/2/y"],
              studio={"name": "JugFuckers"}),
        {"isVR": False},
    )
    assert result["urls"] == [
        "https://www.brazzers.com/video/1/x",
        "https://www.brazzers.com/pornstar/2/y",
    ]
    assert result["studio"]["name"] == "Jug Fuckers"


def test_brazzers_vr_uses_vr_domain():
    result = aylo_sites.brazzers_postprocess(
        scene(urls=["https://www.brazzers.com/scene/1/x"]), {"isVR": True})
    assert result["urls"] == ["https://www.brazzersvr.com/video/1/x"]


def test_brazzers_live_tag_overrides_studio():
    result = aylo_sites.brazzers_postprocess(
        scene(tags=[{"name": "Brazzers Live"}]), {})
    assert result["studio"]["name"] == "Brazzers Live"


def test_czechhunter_replaces_bigstr_host():
    result = aylo_sites.czechhunter_postprocess(
        scene(urls=["https://www.bigstr.com/scene/1/x"],
              studio={"name": "Debt Dandy"}),
        {},
    )
    assert result["urls"] == ["https://www.debtdandy.com/scene/1/x"]


def test_gaywire_rewrites_host_and_parent():
    result = aylo_sites.gaywire_postprocess(
        scene(urls=["https://www.bangbros.com/scene/1/x"],
              studio={"name": "Its Gonna Hurt",
                      "parent": {"name": "BangBros"}}),
        {},
    )
    assert result["urls"] == ["https://gaywire.com/scene/1/x"]
    assert result["studio"]["name"] == "It's Gonna Hurt"
    assert result["studio"]["parent"]["name"] == "Gay Wire"


def test_gaywire_guy_selector_uses_own_host():
    result = aylo_sites.gaywire_postprocess(
        scene(urls=["https://www.bangbros.com/scene/1/x"],
              studio={"name": "Guy Selector"}),
        {},
    )
    assert result["urls"] == ["https://www.guyselector.com/scene/1/x"]


def test_letsdoeit_renames_nested_studio():
    result = aylo_sites.letsdoeit_postprocess(
        scene(studio={"name": "Lets Doe It",
                      "parent": {"name": "Lets Doe It"}}),
        {},
    )
    assert result["studio"]["name"] == "LetsDoeIt"
    assert result["studio"]["parent"]["name"] == "LetsDoeIt"


def test_mofos_uses_iknowthatgirl_host():
    result = aylo_sites.mofos_postprocess(
        scene(urls=["https://www.mofos.com/scene/1/x"],
              studio={"name": "I Know That Girl"}),
        {},
    )
    assert result["urls"] == ["https://www.iknowthatgirl.com/scene/1/x"]


def test_mofos_renames_lpi():
    result = aylo_sites.mofos_postprocess(
        scene(studio={"name": "lpi"}), {})
    assert result["studio"]["name"] == "Let's Post It"


def test_realitykings_uses_lookathernow_host():
    result = aylo_sites.realitykings_postprocess(
        scene(urls=["https://www.realitykings.com/scene/1/x"],
              studio={"name": "Look At Her Now"}),
        {},
    )
    assert result["urls"] == ["https://www.lookathernow.com/scene/1/x"]


def test_levi_scene_uses_manipulative_media_and_site_url():
    postprocess = aylo_sites.get_site("mypervyfamily").postprocess
    result = postprocess(
        scene(urls=["https://www.leviproductions.com/scene/1/x"]),
        {"id": 99, "title": "Public Restroom Sex"},
    )
    assert result["studio"]["parent"]["name"] == "Manipulative Media"
    assert result["urls"] == [
        "https://www.mypervyfamily.com/video/99/public-restroom-sex"]


def test_sexyhub_rewrites_lookup_urls_to_the_dane_jones_token():
    url = "https://www.sexyhub.com/scene/123/a-scene"
    assert aylo_sites.sexyhub_prepare_url(url) == (
        "https://www.danejones.com/scene/123/a-scene")
    assert aylo_sites.sexyhub_prepare_fragment(
        {"urls": [url, "https://www.lesbea.com/scene/2/x"]})["urls"] == [
        "https://www.danejones.com/scene/123/a-scene",
        "https://www.lesbea.com/scene/2/x",
    ]


def test_sexyhub_postprocess_uses_studio_domain_and_modelprofile():
    result = aylo_sites.sexyhub_postprocess(
        scene(
            urls=["https://www.sexyhub.com/model/1/jane",
                  "https://www.danejones.com/scene/2/x"],
            studio={"name": "Lesbea", "parent": {"name": "SexyHub"}},
        ),
        {},
    )
    assert result["urls"] == [
        "https://www.lesbea.com/modelprofile/1/jane",
        "https://www.lesbea.com/scene/2/x",
    ]
    assert result["studio"]["parent"]["name"] == "Sexy Hub"


def test_sexyhub_postprocess_defaults_to_sexyhub_domain():
    result = aylo_sites.sexyhub_postprocess(
        scene(urls=["https://www.sexyhub.com/scene/1/x"],
              studio={"name": "Massage Rooms"}),
        {},
    )
    assert result["urls"] == ["https://www.sexyhub.com/scene/1/x"]


def test_why_not_bi_flattens_studio_and_filters_other_sites():
    result = aylo_sites.whynotbi_postprocess(
        scene(studio={"name": "WhyNotBy", "parent": {"name": "Men"}}), {})
    assert result["studio"] == {"name": "Why Not Bi"}
    assert aylo_sites.is_whynotbi(
        {"urls": ["https://www.whynotbi.com/scene/1/x"]})
    assert not aylo_sites.is_whynotbi(
        {"urls": ["https://www.men.com/scene/1/x"]})


@pytest.mark.parametrize("key", sorted(aylo_sites.SITES))
def test_site_package_files_exist(key):
    site = aylo_sites.SITES[key]
    directory = ROOT.parent / key
    assert (directory / f"{key}.yml").is_file()
    assert (directory / f"{key}_scraper.py").is_file()
    manifest = (directory / "manifest").read_text(encoding="utf-8")
    assert manifest.startswith("id: ")
    assert f"- {key}.yml" in manifest
    assert f"- {key}_scraper.py" in manifest


def test_family_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest

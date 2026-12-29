import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import adulttime_scraper as at  # noqa: E402

SCENE = {
    "clip_id": 289773,
    "title": "A Messy Detention",
    "description": "<p>A messy detention scene.</p>",
    "clip_length": "00:32:48",
    "length": 1968,
    "release_date": "2026-09-22",
    "sitename": "puretaboo",
    "sitename_pretty": "Pure Taboo",
    "studio_name": "Pure Taboo",
    "network_name": "Pure Taboo",
    "network_id": 9,
    "availableOnSite": ["puretaboo"],
    "url_title": "A-Messy-Detention",
    "mainChannel": {"id": "puretaboo", "name": "Pure Taboo"},
    "pictures": {
        "1920x1080": "/164903/164903_01/previews/top.jpg",
        "nsfw": {"top": {"1920x1080": "/164903/164903_01/previews/top.jpg"}},
    },
    "actors": [
        {"actor_id": "92664", "name": "Coco Lovelock", "gender": "female",
         "url_name": "Coco-Lovelock"},
    ],
    "categories": [{"name": "Blonde"}],
    "content_tags": ["straight"],
}

PERFORMER = {
    "actor_id": 124952,
    "name": "Matty Mila Perez",
    "gender": "female",
    "url_name": "Matty-Mila-Perez",
    "description": "Matty Mila Perez is a performer.",
    "availableOnSite": ["assholefever"],
    "pictures": {"500x750": "/124952/124952_500x750.jpg"},
    "attributes": {
        "alternate_names": "Matty Perez",
        "eye_color": "Brown",
        "hair_color": "Brunette",
        "ethnicity": "Caucasian",
        "height": "5' 5\"",
        "weight": "120 lbs",
        "home": "United States",
    },
}

PHOTOSET = {
    "set_id": 164479,
    "title": "Strapped-On And Spied On",
    "description": "<p>Photo set description.</p>",
    "date_online": "2026-12-24",
    "sitename": "girlsway",
    "studio_name": "Girlsway",
    "network_name": "Girlsway",
    "availableOnSite": ["girlsway"],
    "url_title": "Strapped-On-And-Spied-On",
    "picture": "/164479/cover.jpg",
    "actors": [{"actor_id": "96745", "name": "River Lynn",
                "url_name": "River-Lynn"}],
    "categories": [{"name": "Lesbian"}],
    "directors": [{"name": "Mike Quasar"}],
}

MOVIE = {
    "movie_id": 165959,
    "title": "Stepmom's Pilfered Panties",
    "description": "A movie description.",
    "date_created": "2026-12-12 00:00:00",
    "length": 7200,
    "sitename": "devilsfilm",
    "studio_name": "Devils Film",
    "network_name": "Devil's Film",
    "availableOnSite": ["devilsfilm", "outofthefamily"],
    "url_title": "Stepmoms-Pilfered-Panties",
    "cover_path": "/165959/165959_stepmoms",
    "categories": [{"name": "MILF"}],
    "directors": [{"name": "Pat Myne"}],
}


def test_ids_from_urls():
    assert at.scene_id_from(
        "https://www.puretaboo.com/en/video/puretaboo/"
        "A-Messy-Detention/289773") == "289773"
    assert at.performer_id_from(
        "https://www.girlsway.com/en/pornstar/view/"
        "Matty-Mila-Perez/124952") == "124952"
    assert at.gallery_id_from(
        "https://www.girlsway.com/en/photo/Strapped-On/164479") == "164479"
    assert at.group_id_from(
        "https://www.devilsfilm.com/en/dvd/Stepmoms/165959") == "165959"


def test_parse_scene_uses_network_studio_and_source_domain():
    url = "https://www.puretaboo.com/en/video/puretaboo/A-Messy-Detention/289773"
    scene = at.parse_scene(SCENE, url)
    assert scene["title"] == "A Messy Detention"
    assert scene["code"] == "289773"
    assert scene["url"] == url
    assert scene["date"] == "2026-09-22"
    assert scene["duration"] == 1968
    assert scene["studio"] == {
        "name": "Pure Taboo",
        "parent": {"name": "Adult Time Originals"},
    }
    assert scene["performers"][0]["url"] == (
        "https://www.puretaboo.com/en/pornstar/view/Coco-Lovelock/92664")
    assert {"name": "Blonde"} in scene["tags"]


def test_parse_scene_builds_url_for_search_hits():
    scene = at.parse_scene(SCENE)
    assert scene["url"] == (
        "https://www.puretaboo.com/en/video/puretaboo/"
        "A-Messy-Detention/289773")


def test_parse_performer():
    performer = at.parse_performer(PERFORMER)
    assert performer["name"] == "Matty Mila Perez"
    assert performer["url"] == (
        "https://www.assholefever.com/en/pornstar/view/"
        "Matty-Mila-Perez/124952")
    assert performer["gender"] == "FEMALE"
    assert performer["height"] == "165"
    assert performer["weight"] == "54"
    assert performer["aliases"] == "Matty Perez"


def test_parse_gallery_and_group():
    gallery = at.parse_gallery(PHOTOSET)
    assert gallery["title"] == "Strapped-On And Spied On"
    assert gallery["code"] == "164479"
    assert gallery["url"] == (
        "https://www.girlsway.com/en/photo/Strapped-On-And-Spied-On/164479")
    assert gallery["photographer"] == "Mike Quasar"
    assert gallery["studio"]["parent"] == {"name": "Girlsway (Network)"}

    original = at.movie_scenes
    at.movie_scenes = lambda movie_id: [{"release_date": "2027-01-29"}]
    try:
        group = at.parse_group(MOVIE)
    finally:
        at.movie_scenes = original
    assert group["name"] == "Stepmom's Pilfered Panties"
    assert group["date"] == "2027-01-29"
    assert group["duration"] == "7200"
    assert group["url"] == (
        "https://www.devilsfilm.com/en/movie/Stepmoms-Pilfered-Panties/165959")


def test_clean_title_strips_site_and_resolution():
    assert at.clean_title(
        "A Messy Detention - PureTaboo - 1080p.mp4") == "A Messy Detention"
    assert at.clean_title("21 Sextury.com - A Roommates Duty.mp4") == (
        "A Roommates Duty")


def test_algolia_searches_are_network_wide(monkeypatch):
    calls = []

    def fake_search(index, payload):
        calls.append((index, payload))
        return {"hits": []}

    monkeypatch.setattr(at, "algolia_search", fake_search)
    at.scene_search("Messy Detention")
    at.scene_by_id("289773")
    at.performer_search("Riley Reid")
    at.performer_by_id("124952")
    at.photoset_by_id("164479")
    at.movie_by_id("165959")

    assert calls[0][0] == "all_scenes"
    assert "filters" not in calls[0][1]
    assert calls[1][1]["filters"] == "clip_id:289773"
    assert calls[2][0] == "all_actors_latest_desc"
    assert calls[3][1]["filters"] == "actor_id:124952"
    assert calls[4][0] == "all_photosets"
    assert calls[5][0] == "all_movies"


def test_missing_searches_return_empty_lists(monkeypatch):
    def fail(*args, **kwargs):
        raise at.ScraperError("boom", status=503)

    monkeypatch.setattr(at, "algolia_search", fail)
    assert at.search_scenes("Title") == []
    assert at.search_performers("Name") == []


def test_manifest_content_hash_matches_files():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    files = re.findall(r"^- (\S+)$", manifest, re.M)
    digest = hashlib.sha256()
    for name in files:
        digest.update((ROOT / name).read_bytes())
    assert f"content_hash: {digest.hexdigest()}" in manifest


NEW_BRAND_DOMAINS = (
    "addicted2girls", "allblackx", "biphoria", "blowpass", "chaosmen",
    "dfxtra", "diabolic", "disruptivefilms", "filthykings",
    "gangbangcreampie", "girlfriendsfilms", "hardx", "interracialvision",
    "lesbianx", "lethalhardcore", "lethalhardcorevr", "mommyblowsbest",
    "onlyteenblowjobs", "pridestudios", "throated", "wicked",
    "zerotolerancefilms",
)


def _brand_scene(available_on_site, sitename, studio, network_name,
                 url_title="Brand-Scene", clip_id="123456"):
    return {
        **SCENE,
        "clip_id": clip_id,
        "title": "Brand Scene",
        "sitename": sitename,
        "sitename_pretty": sitename,
        "studio_name": "Adult Time",
        "availableOnSite": [available_on_site],
        "mainChannel": {"id": sitename.lower(), "name": studio,
                        "type": "network"},
        "network_name": network_name,
        "url_title": url_title,
    }


def test_new_brand_scene_urls_use_their_public_domains():
    scene = at.parse_scene(_brand_scene(
        "ATLTabooHeat", "ATLTabooHeat", "Taboo Heat", "Taboo Heat",
        "Free-Family-Use-Vol-4---Backpedaling", "195500"))
    assert scene["url"] == (
        "https://www.tabooheat.com/en/video/ATLTabooHeat/"
        "Free-Family-Use-Vol-4---Backpedaling/195500")
    assert scene["studio"] == {"name": "Adult Time x Taboo Heat"}

    scene = at.parse_scene(_brand_scene(
        "allblackx-channel", "allblackx-channel", "AllBlackX", "AllBlackX"))
    assert scene["url"] == (
        "https://www.allblackx.com/en/video/allblackx-channel/"
        "Brand-Scene/123456")
    assert scene["studio"] == {"name": "AllBlackX"}


def test_unmapped_brands_fall_back_to_adulttime_urls():
    scene = at.parse_scene(_brand_scene(
        "Vixen", "Vixen", "Vixen", "Vixen",
        "Nympho-Doesnt-Play-Games-Just-Fucks", "194559"))
    assert scene["url"] == (
        "https://www.adulttime.com/en/video/Vixen/"
        "Nympho-Doesnt-Play-Games-Just-Fucks/194559")
    assert scene["studio"] == {"name": "Adult Time x Vixen"}

    performer = at.parse_performer({
        **PERFORMER,
        "availableOnSite": ["Vixen"],
    })
    assert performer["url"] == (
        "https://www.adulttime.com/en/pornstar/view/"
        "Matty-Mila-Perez/124952")


def test_new_brand_performer_urls_use_public_domains():
    performer = at.parse_performer({
        **PERFORMER,
        "availableOnSite": ["atlmommyblowsbest"],
    })
    assert performer["url"] == (
        "https://www.mommyblowsbest.com/en/pornstar/view/"
        "Matty-Mila-Perez/124952")


def test_new_brand_photosets_infer_studio_without_main_channel():
    hit = {
        **PHOTOSET,
        "title": "Lesbian Cheerleader Scene 2",
        "sitename": "ATLAddicted2Girls",
        "studio_name": "Adult Time",
        "network_name": "Addicted2Girls",
        "availableOnSite": ["ATLAddicted2Girls"],
        "url_title": "Lesbian-Cheerleader-Scene-2",
        "set_id": 88894,
    }
    hit.pop("mainChannel", None)
    hit.pop("serie_name", None)
    gallery = at.parse_gallery(hit)
    assert gallery["studio"] == {"name": "Addicted 2 Girls"}
    assert gallery["url"] == (
        "https://www.addicted2girls.com/en/photo/"
        "Lesbian-Cheerleader-Scene-2/88894")


def test_brand_domains_are_declared_in_manifest():
    manifest = (ROOT / "manifest").read_text(encoding="utf-8")
    actions = (ROOT / "adulttime.yml").read_text(encoding="utf-8")
    for domain in NEW_BRAND_DOMAINS:
        assert domain in at.PUBLIC_DOMAINS
        assert f"{domain}.com/en/video/" in manifest
        assert f"{domain}.com/en/video/" in actions
        assert f"{domain}.com/en/pornstar/" in manifest
        assert f"{domain}.com/en/photo/" in manifest
    # Community scrapers already cover these brand sites; do not duplicate
    # their URL routing inside the Adult Time package.
    for domain in ("evilangel", "genderxfilms", "tabooheat"):
        assert f"{domain}.com/en/video/" not in manifest
        assert f"{domain}.com/en/video/" not in actions
        assert domain in at.PUBLIC_DOMAINS

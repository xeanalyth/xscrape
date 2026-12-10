import sys
import json
import os
import re
import difflib
import warnings
from datetime import datetime
from pathlib import Path

# Stash injects the community helper directory for community scrapers. Local
# packages live under me/, so add the shared community helpers explicitly.
_here = Path(__file__).resolve()
for _base in (_here.parent, _here.parents[1], _here.parents[2]):
    _community = _base / "community"
    if (_community / "py_common").is_dir():
        sys.path.insert(0, str(_community))
        break

from py_common.deps import ensure_requirements
from py_common import graphql

with warnings.catch_warnings():
    # The pure-Python fallback is fine; the missing Rust extension warning is noise.
    warnings.simplefilter("ignore", UserWarning)
    ensure_requirements("fastbencode")
    from fastbencode import bdecode  # noqa: E402

TORRENTS_PATH = Path(os.environ.get("TORRENTS_PATH", "torrents"))


def _normalise_tag_list(tags):
    """Normalise tag names and deduplicate them at the Stash boundary."""
    shared = Path(__file__).resolve().parents[1] / "_xscrape_shared"
    if shared.is_dir() and str(shared) not in sys.path:
        sys.path.insert(0, str(shared))
    from xscrape_common.tags import normalise_tag_list
    return normalise_tag_list(tags)


def get_scene_data(fragment_data):
    scene_id = fragment_data.get("id")
    if not scene_id:
        return {}
    scene_title = fragment_data.get("title") or ""
    scene_files = []

    response = graphql.callGraphQL("""
    query FileInfoBySceneId($id: ID) {
      findScene(id: $id) {
        files {
          path
          size
        }
      }
    }""", {"id": scene_id})

    if response and response["findScene"]:
        for f in response["findScene"]["files"]:
            scene_files.append({"filename": os.path.basename(f["path"]), "size": f["size"]})
        return {"id": scene_id, "title": scene_title, "files": scene_files}
    return {}

def process_tags_performers(tagList):
    return map(lambda tag: decode_bytes(tag).replace('.', ' '), tagList)

def process_description_bbcode(description):
    #Remove image tags
    res = re.sub(r'\[img\]([^\[]*)\[\/img\]',r"", description )

    #Remove bbcode & replace with the contained text
    res = re.sub(r'\[.*?\]([^\[]*)\[\/(?:b|i|u|s|url|quote)\]',r"\1", res )

    #Cleanup any bbcode tags that may have been left behind
    res = re.sub(r'\[.*?\]',r'',res)

    #Remove excessive newlines
    res = re.sub(r'[\r|\n]{3,}', '\r\n\r\n', res)
    return res.strip()

def get_torrent_metadata(torrent_data):
    res = {}

    if b"metadata" in torrent_data:
        if b"title" in torrent_data[b"metadata"]:
            res["title"] = decode_bytes(torrent_data[b"metadata"][b"title"])
        if b"cover url" in torrent_data[b"metadata"]:
            res["image"] = decode_bytes(torrent_data[b"metadata"][b"cover url"])
        if b"description" in torrent_data[b"metadata"]:
            res["details"] = process_description_bbcode(decode_bytes(torrent_data[b"metadata"][b"description"]))
        if b"taglist" in torrent_data[b"metadata"]:
            res["tags"] = _normalise_tag_list(
                [{"name": decode_bytes(t)}
                 for t in torrent_data[b"metadata"][b"taglist"]])
        if b"taglist" in torrent_data[b"metadata"]:
            res["performers"]=[{"name":x} for x in process_tags_performers(torrent_data[b"metadata"][b"taglist"])]
        if b"creation date" in torrent_data:
            res["date"] = datetime.fromtimestamp(torrent_data[b"creation date"]).strftime("%Y-%m-%d")
    if b"comment" in torrent_data:
        res["url"] = decode_bytes(torrent_data[b"comment"])
    return res


def decode_bytes(s, encodings=("utf-8", "latin-1")):
    for enc in encodings:
        try:
            return s.decode(enc)
        except UnicodeDecodeError:
            pass
    return s.decode("utf-8", "ignore")


def scene_in_torrent(scene_data, torrent_data):
    for scene in scene_data["files"]:
        if b"length" in torrent_data[b"info"]:
            if scene["filename"] in decode_bytes(torrent_data[b"info"][b"name"]) and torrent_data[b"info"][b"length"] == scene["size"]:
                return True
        elif b"files" in torrent_data[b"info"]:
            for file in torrent_data[b"info"][b"files"]:
                if scene["filename"] in decode_bytes(file[b"path"][-1]) and file[b"length"] == scene["size"]:
                    return True


def process_torrents(scene_data):
    if scene_data:
        for name in TORRENTS_PATH.glob("*.torrent"):
            with open(name, "rb") as f:
                torrent_data = bdecode(f.read())
                if scene_in_torrent(scene_data, torrent_data):
                    return get_torrent_metadata(torrent_data)
    return {}

def similarity_file_name(search, fileName):
    result = difflib.SequenceMatcher(a=search.lower(), b=fileName.lower())
    return result.ratio()

def cleanup_name(name):
    ret = str(name)
    ret = ret.removeprefix("torrents\\").removesuffix(".torrent")
    return ret

def run(action, payload):
    if action == "query":
        return process_torrents(get_scene_data(payload))
    if action == "fragment":
        filename = payload.get("url")
        if not filename:
            return {}
        try:
            with open(filename, "rb") as handle:
                return get_torrent_metadata(bdecode(handle.read()))
        except OSError:
            return {}
    if action == "search":
        search = str(payload.get("name") or "")
        torrents = list(TORRENTS_PATH.rglob("*.torrent")) if TORRENTS_PATH.exists() else []
        if not torrents:
            return []
        ratios = {}
        for torrent in torrents:
            clean_name = cleanup_name(torrent)
            ratios[round(10000 * (1 - similarity_file_name(search, clean_name)))] = {
                "url": str(torrent.absolute()),
                "title": clean_name,
            }
        return list(dict(sorted(ratios.items())[:5]).values())
    return {}


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    empty = [] if action == "search" else {}
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if not isinstance(payload, dict):
            payload = {}
        print(json.dumps(run(action, payload)))
    except Exception as exc:  # keep Stash scraper output valid
        print(f"error: {exc}", file=sys.stderr)
        print(json.dumps(empty))

# Last Updated May 29, 2024

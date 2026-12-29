# SPDX-License-Identifier: AGPL-3.0-or-later
"""yt-dlp extractor plugin for the ExtremeMoviePass network.

Every site in the network is a Next.js tour. The public scene tokenize
endpoint returns the metadata object and a signed HLS master playlist URL, so
the extractor reads that JSON directly instead of parsing the HTML page.

Install from this folder:

    mkdir -p ~/.config/yt-dlp/plugins/extrememoviepass
    ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/extrememoviepass/yt_dlp_plugins
"""

from __future__ import annotations

import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import ExtractorError

__all__ = ["ExtremeMoviePassIE"]

_HOSTS = (
    'allthoseboobs.com', 'allthosegirlfriends.com', 'allthosegirls.com', 'allthosemoms.com',
    'amateur18.tv', 'analfrench.com', 'asianhotbunnies.com', 'bangmyboobies.com',
    'bigbreast.tv', 'bigmacky.com', 'bizarix.com', 'bosslesson.com',
    'boundmybitch.com', 'brasilextreme.com', 'brazilianerotic.com', 'brazilpartyorgy.com',
    'bukkakeorgy.com', 'candidcrush.com', 'castingbunnies.com', 'chubbyworlds.com',
    'crazybeauties.com', 'crazyfetishpass.com', 'crazymonstercock.com', 'crazymouthmeat.com',
    'crazyoldmoms.com', 'crazypeegirls.com', 'crazypregnant.com', 'crazyspandexgirls.com',
    'cumrotic.com', 'czechsuperstars.com', 'deep-throat.tv', 'dildopenetrations.com',
    'dirtyclinic.com', 'dirtyprivate.com', 'dporgasm.com', 'exgfsexxx.com',
    'extrememoviepass.com', 'extremetranny.com', 'fetishtransformation.com', 'firstanalteens.com',
    'fistingfiles.com', 'flexiangels.com', 'flexidolls.com', 'flexifetishgirls.com',
    'flexigirls.com', 'frenchpickups.com', 'fuckonstreet.com', 'fuckthosechicks.com',
    'fuckthosemoms.com', 'germanpickups.com', 'germanstreets.com', 'glamourinfetish.com',
    'goldwinpass.com', 'grandpalove.com', 'grannyguide.com', 'herfirstkisses.com',
    'hotpartysex.com', 'hotrubberbabes.com', 'ilikefetish.com', 'ilikehandjobs.com',
    'indianrealporn.com', 'juicynudists.com', 'kellyinspandex.com', 'latinlesbea.com',
    'latinwildparties.com', 'lederhosengangbang.com', 'lookiamhairy.com', 'lynnhd.com',
    'maturepickup.com', 'milfpower.com', 'mountainfuckfest.com', 'mybangvan.com',
    'mybitchkate.com', 'naughtybi.com', 'nylonworlds.com', 'onlybreast.com',
    'onlytaboo.com', 'pervertclips.com', 'pornonstage.com', 'povmovies.com',
    'preggolovers.com', 'publiccrush.com', 'purekisses.com', 'purepee.com',
    'purolatinas.com', 'realgangbangs.com', 'realitytaboo.com', 'realporn.xxx',
    'realteendolls.com', 'rioanal.com', 'riobang.com', 'safarisex.com',
    'sapphiclovers.com', 'scandalonstage.com', 'scandiporn.com', 'schoolgirllust.com',
    'sexfair.xxx', 'sexflexvideo.com', 'sexycuckold.com', 'shinykitty.com',
    'slipperymassage.com', 'smoke-city.com', 'spandexporn.com', 'sweetpartychicks.com',
    'thiswife.com', 'vidzflix.com', 'virtualxporn.com', 'voyeurpapy.com',
    'whoresinpublic.com', 'wildgangbangs.com', 'wildgroupsex.com', 'youngbondageteens.com',
)

_HOST_PATTERN = "|".join(
    re.escape(host) for host in sorted(_HOSTS, key=len, reverse=True)
)
_DATE_RE = re.compile(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})")


def _clean_text(value):
    if value is None:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = " ".join(text.split())
    return text or None


def _duration(value):
    if value in (None, ""):
        return None
    parts = str(value).strip().split(":")
    if len(parts) > 3 or not all(
            re.fullmatch(r"\d+(?:\.\d+)?", part) for part in parts):
        return None
    return round(sum(float(part) * 60 ** i
                     for i, part in enumerate(reversed(parts)))) or None


def _upload_date(value):
    match = _DATE_RE.search(str(value or ""))
    if not match:
        return None
    year, month, day = match.groups()
    return f"{year}{int(month):02d}{int(day):02d}"


class ExtremeMoviePassIE(InfoExtractor):
    IE_NAME = "extrememoviepass"
    _VALID_URL = (
        r"https?://(?:www\.)?(?:" + _HOST_PATTERN + r")/videos/"
        r"(?P<id>[^/?#]+)(?:[/?#]|$)"
    )
    _TESTS = [
        {
            "url": (
                "https://allthoseboobs.com/videos/"
                "carmen-screws-with-dildo"
            ),
            "info_dict": {
                "id": "carmen-screws-with-dildo",
                "ext": "mp4",
                "title": "Carmen screws with dildo",
                "upload_date": "20260915",
                "duration": 944,
                "age_limit": 18,
                "cast": ["Carmen Collins", "Cindy Dollar"],
            },
            "params": {"skip_download": True},
        },
        {
            "url": (
                "https://extrememoviepass.com/videos/"
                "carmen-screws-with-dildo"
            ),
            "only_matching": True,
        },
        {
            "url": (
                "https://vidzflix.com/videos/"
                "carmen-screws-with-dildo"
            ),
            "only_matching": True,
        },
    ]

    def _real_extract(self, url):
        video_id = self._match_id(url)
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.urlencode({"tokenize": "videos"})
        tokenize_url = (
            f"{parsed.scheme}://{parsed.netloc}/api/scenes/tokenize/"
            f"{urllib.parse.quote(video_id, safe='')}?{query}"
        )
        data = self._download_json(
            tokenize_url, video_id,
            headers={"Referer": url},
            note="Downloading scene metadata")
        if not isinstance(data, dict):
            raise ExtractorError("Unexpected scene metadata response",
                                 expected=True)
        hls_playlist = data.get("hls_playlist")
        if not hls_playlist:
            raise ExtractorError(
                "The scene has no public HLS playlist", expected=True)

        formats = self._extract_m3u8_formats(
            hls_playlist, video_id, "mp4",
            entry_protocol="m3u8_native", m3u8_id="hls",
            headers={"Referer": url}, fatal=True)
        for fmt in formats:
            fmt.setdefault("http_headers", {}).setdefault("Referer", url)

        title = _clean_text(data.get("title"))
        if not title:
            raise ExtractorError("Unable to extract video title", expected=True)

        info = {
            "id": video_id,
            "title": title,
            "formats": formats,
            "age_limit": 18,
        }
        if description := _clean_text(data.get("description")):
            info["description"] = description
        if upload_date := _upload_date(data.get("publish_date")):
            info["upload_date"] = upload_date
        duration = (_duration(data.get("seconds_duration"))
                    or _duration(data.get("videos_duration")))
        if duration:
            info["duration"] = duration
        thumbnail = data.get("thumb")
        if not thumbnail:
            extra = data.get("extra_thumbnails")
            if isinstance(extra, list) and extra:
                thumbnail = extra[0]
        if thumbnail:
            info["thumbnail"] = thumbnail
        cast = [
            name for name in (
                _clean_text(item) for item in data.get("models") or [])
            if name
        ]
        if cast:
            info["cast"] = cast
        tags = []
        for item in data.get("tags") or []:
            if str(item).strip().casefold().startswith("css - "):
                continue
            name = _clean_text(item)
            if name:
                tags.append(name)
        if tags:
            info["tags"] = tags
        return info

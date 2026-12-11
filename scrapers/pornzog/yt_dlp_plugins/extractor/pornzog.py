"""yt-dlp extractor plugin for pornzog.com.

PornZog is an aggregator: its video pages embed a player from one of several
partner sites (PornL, Txxx, Vxxx, ...).  The partner site exposes the actual
media through its ``/api/videofile.php`` endpoint, which returns download URLs
behind a deliberately obfuscated base64 variant.

The obfuscation is the player's own ``base164_decode``: the alphabet replaces
A/B/C/E/M with Cyrillic homoglyphs and uses ``.``, ``,`` and ``~`` for ``+``,
``/`` and ``=``.  The decoded value is a site-relative ``/get_file/`` path; the
partner site redirects it to a short-lived CDN URL.
"""

from __future__ import annotations

import datetime
import html
import re
import urllib.parse

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.utils import (
    ExtractorError,
    determine_ext,
    int_or_none,
    parse_iso8601,
    str_or_none,
    update_url_query,
    urljoin,
)

__all__ = ['PornZogIE']


# The player's custom base64 alphabet.  Positions 0, 1, 2, 4 and 12 are the
# Cyrillic letters А, В, С, Е and М, not the Latin ones.
_B64_ALPHABET = (
    '\u0410\u0412\u0421D\u0415FGHIJKL\u041cNOPQRSTUVWXYZ'
    'abcdefghijklmnopqrstuvwxyz0123456789.,~'
)

# Some servers emit plain ASCII for the homoglyph positions; map them back so
# the decoder is tolerant of both spellings.
_HOMOGLYPHS = str.maketrans({
    'A': '\u0410', 'B': '\u0412', 'C': '\u0421',
    'E': '\u0415', 'M': '\u041c',
})

_PROVIDER_ID_RE = re.compile(
    r'/embed(?:\.php\?(?:[^#]*?&)?id=|(?:-|/))(?P<id>\d+)')

_FORMAT_RANKS = {
    '4k': 2160,
    '2160': 2160,
    '2k': 1440,
    '1440': 1440,
    'fhd': 1080,
    '1080': 1080,
    'hd': 720,
    '720': 720,
    'hq': 720,
    'sd': 480,
    '480': 480,
    'lq': 360,
    '360': 360,
    'mobile': 360,
}


def _decode_provider_url(value):
    """Decode the player's obfuscated ``video_url`` value.

    Mirrors the player's ``base164_decode``: strip everything that is not in
    the alphabet, decode four characters at a time, then percent-decode.
    """
    if not value:
        return None
    if isinstance(value, str) and value.startswith(
            ('http://', 'https://', '//', '/')):
        return value

    text = ''.join(
        char for char in str(value).translate(_HOMOGLYPHS)
        if char in _B64_ALPHABET)
    if not text:
        return None

    decoded = bytearray()
    for offset in range(0, len(text), 4):
        chunk = text[offset:offset + 4]
        values = [_B64_ALPHABET.index(char) for char in chunk]
        values += [64] * (4 - len(values))
        first, second, third, fourth = values

        decoded.append((first << 2 | second >> 4) & 0xFF)
        if third != 64:
            decoded.append(((second & 0x0F) << 4 | third >> 2) & 0xFF)
        if fourth != 64:
            decoded.append(((third & 0x03) << 6 | fourth) & 0xFF)

    return urllib.parse.unquote(decoded.decode('utf-8', 'replace'))


def _format_label(value):
    if isinstance(value, list):
        value = next((item for item in value if item), None)
    text = str_or_none(value) or ''
    text = re.sub(r'^[_.]+', '', text.rsplit('.', 1)[0]).strip('_')
    return text or 'default'


def _format_preference(label):
    label = label.lower()
    match = re.search(r'(\d{3,4})p?', label)
    if match:
        return int(match.group(1))
    return _FORMAT_RANKS.get(label, 0)


class PornZogIE(InfoExtractor):
    _VALID_URL = r'''(?x)
        https?://(?:www\.)?pornzog\.com/
        (?:
            video/(?P<id>\d+)(?:/(?P<display_id>[^/?#]+))?/?
            |
            embed\.php\?(?:[^#]*?&)?id=(?P<embed_id>\d+)
        )
    '''

    _TESTS = [{
        'url': 'https://pornzog.com/video/27793390/threesome-sensual-tickle-challenge/',
        'info_dict': {
            'id': '27793390',
            'ext': 'mp4',
            'title': 'Threesome Sensual Tickle Challenge',
            'duration': 120,
            'upload_date': '20260603',
            'thumbnail': r're:^https?://tn1\.pornzog\.com/media/videos/tmb/',
            'uploader': 'PornL',
            'age_limit': 18,
        },
    }, {
        'url': 'https://pornzog.com/embed.php?id=27793390',
        'only_matching': True,
    }]

    def _player_block(self, webpage):
        """Return the contents of the first ``<div class="player">`` block."""
        marker = '<div class="player">'
        start = webpage.find(marker)
        if start == -1:
            return webpage
        start += len(marker)

        depth = 1
        for match in re.finditer(r'<div\b[^>]*>|</div>', webpage[start:]):
            depth += -1 if match.group(0).startswith('</div>') else 1
            if depth == 0:
                return webpage[start:start + match.start()]
        return webpage[start:]

    def _find_embed_url(self, webpage):
        block = self._player_block(webpage)
        for match in re.finditer(
                r'<iframe[^>]+src=(["\'])(?P<url>[^"\']+)\1', block):
            src = html.unescape(match.group('url')).strip()
            if not src or 'pornzog.com/embed.php' in src:
                continue
            if _PROVIDER_ID_RE.search(src):
                return urljoin('https://pornzog.com/', src)
        return None

    def _extract_formats(self, files, host, referer):
        if isinstance(files, dict):
            files = files.get('files') or files.get('videos') or []
        if not isinstance(files, list):
            return []

        formats = []
        used_ids = set()
        for item in files:
            if not isinstance(item, dict):
                continue

            decoded = _decode_provider_url(item.get('video_url'))
            if not decoded:
                continue

            raw_format = item.get('format')
            if isinstance(raw_format, list):
                raw_format = next((item for item in raw_format if item), None)

            label = _format_label(raw_format)
            if label in used_ids:
                label = f'{label}-{len(formats)}'
            used_ids.add(label)

            format_url = urljoin(f'https://{host}/', decoded)
            formats.append({
                'url': format_url,
                'format_id': label,
                'format_note': None if label == 'default' else label,
                'ext': determine_ext(decoded) or determine_ext(
                    str_or_none(raw_format) or '') or 'mp4',
                'preference': _format_preference(label),
                'http_headers': {'Referer': referer},
            })

        return formats

    def _real_extract(self, url):
        mobj = self._match_valid_url(url)
        video_id = mobj.group('id') or mobj.group('embed_id')

        # /video/<id>/ redirects to the slugged canonical page, which carries
        # the OpenGraph metadata and the partner-player iframe.
        page_url = url if mobj.group('id') else f'https://pornzog.com/video/{video_id}/'
        webpage = self._download_webpage(
            page_url, video_id, note='Downloading video page')

        title = (
            self._og_search_title(webpage, default=None)
            or self._html_extract_title(webpage, default=None))
        if not title:
            raise ExtractorError('Unable to extract video title', expected=True)

        embed_url = self._find_embed_url(webpage)
        if not embed_url:
            raise ExtractorError(
                'Unable to find the embedded video player', expected=True)

        provider_match = _PROVIDER_ID_RE.search(embed_url)
        if not provider_match:
            raise ExtractorError(
                f'Unable to extract a player id from {embed_url}', expected=True)

        parsed = urllib.parse.urlsplit(embed_url)
        host = parsed.hostname or ''
        if not host:
            raise ExtractorError(
                f'Unable to extract a player host from {embed_url}',
                expected=True)

        # Some partner sites are aliases: videotxxx.com redirects to txxx.com
        # and videovoyeurhit.com to voyeurhit.com.  The CDN only accepts the
        # canonical host in the Referer, so follow the API redirect first.
        json_text, urlh = self._download_webpage_handle(
            update_url_query(f'https://{host}/api/videofile.php', {
                'video_id': provider_match.group('id'),
                'lifetime': 86400,
            }),
            video_id,
            note='Downloading video file info',
            headers={'Referer': embed_url},
        )
        files = self._parse_json(json_text, video_id)

        # ``Response.url`` is current; older yt-dlp/urllib handles only have
        # ``geturl()``.
        final_url = getattr(urlh, 'url', None)
        if not final_url:
            geturl = getattr(urlh, 'geturl', None)
            final_url = geturl() if callable(geturl) else ''
        canonical_host = (
            urllib.parse.urlsplit(final_url or '').hostname or host)
        parsed_embed = urllib.parse.urlsplit(embed_url)
        referer = urllib.parse.urlunsplit((
            parsed_embed.scheme or 'https',
            canonical_host,
            parsed_embed.path,
            parsed_embed.query,
            '',
        ))

        formats = self._extract_formats(files, canonical_host, referer)
        if not formats:
            raise ExtractorError(
                'No downloadable video files found', expected=True)

        thumbnail = self._og_search_thumbnail(webpage, default=None)
        if thumbnail:
            # The og:image host returns 404; the same path is served by tn1.
            thumbnail = re.sub(
                r'^https?://(?:www\.)?pornzog\.com/media/videos/tmb/',
                'https://tn1.pornzog.com/media/videos/tmb/',
                thumbnail)

        info = {
            'id': video_id,
            'display_id': mobj.group('display_id'),
            'title': title,
            'formats': formats,
            'age_limit': 18,
            'webpage_url': self._og_search_url(webpage, default=page_url),
            'thumbnail': thumbnail,
            'description': self._og_search_description(webpage, default=None),
            'duration': int_or_none(
                self._og_search_property(
                    'video:duration', webpage, default=None)),
        }

        release_date = self._og_search_property(
            'video:release_date', webpage, default=None)
        timestamp = parse_iso8601(release_date) if release_date else None
        if timestamp is not None:
            info['timestamp'] = timestamp
            info['upload_date'] = datetime.datetime.fromtimestamp(
                timestamp, datetime.timezone.utc).strftime('%Y%m%d')

        source_match = re.search(
            r'<p class="date-added">.*?from\s*<a[^>]+'
            r'href="/search/\?site=([^"]+)"[^>]*>(.*?)</a>',
            webpage, re.S)
        if source_match:
            source_id = html.unescape(source_match.group(1)).strip()
            source_name = html.unescape(source_match.group(2)).strip()
            if source_name:
                info['uploader'] = source_name
            if source_id:
                info['uploader_id'] = source_id
                info['uploader_url'] = (
                    f'https://pornzog.com/search/?site={urllib.parse.quote(source_id)}')

        info['cast'] = self._extract_list(webpage, 'models-list')
        info['tags'] = self._extract_list(webpage, 'tags-list')

        return info

    def _extract_list(self, webpage, class_name):
        block = self._search_regex(
            rf'<ul[^>]+class="[^"]*\b{re.escape(class_name)}\b[^"]*"[^>]*>'
            rf'(.*?)</ul>',
            webpage, class_name, default='', flags=re.S)
        names = []
        for match in re.finditer(r'<a[^>]*>(.*?)</a>', block, re.S):
            name = html.unescape(re.sub(r'<[^>]+>', '', match.group(1))).strip()
            if name and name not in names:
                names.append(name)
        return names

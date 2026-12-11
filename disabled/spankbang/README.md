# SpankBang yt-dlp plugin

Local yt-dlp extractor for **spankbang.com**.

## Files

| Path | Purpose |
| --- | --- |
| `yt_dlp_plugins/extractor/spankbang.py` | `SpankBangIE` override plus `SpankBangMirrorIE`. |
| `tests/test_spankbang_ytdlp.py` | Offline tests (monkeypatched downloads and recorded fixtures). |
| `tests/fixtures/` | Current page, API-fallback page, removed page and Cloudflare page. |

## Install

Put this folder's `yt_dlp_plugins` package in a yt-dlp plugin root:

```bash
mkdir -p ~/.config/yt-dlp/plugins/spankbang
cp -r yt_dlp_plugins ~/.config/yt-dlp/plugins/spankbang/
```

Then point yt-dlp at the root that contains the site folder:

```bash
yt-dlp --plugin-dirs ~/.config/yt-dlp/plugins '<url>'
```

The plugin root contains one directory per site (`plugins/spankbang`,
`plugins/xnxx`, ...), each with its own `yt_dlp_plugins` package.

## Cloudflare requirement

SpankBang is behind Cloudflare. A plain HTTP client, the mobile site and the
`/api/videos/stream` endpoint all return `HTTP Error 403: Forbidden` or a
"Just a moment..." challenge. yt-dlp must use TLS impersonation:

```bash
pip install curl_cffi
# or
pip install "yt-dlp[default]"
```

Without `curl_cffi`, the extractor raises an `ExtractorError` explaining how to
install it. If Cloudflare still challenges the request, the same error is
shown instead of a bare 403.

The request deliberately adds only `Referer`. Cloudflare fingerprints the full
header set; overriding `Accept` or `Upgrade-Insecure-Requests` while using an
impersonation target caused a 403 during testing. yt-dlp's impersonation layer
supplies the matching browser headers.

## Extraction path

1. Normalise the input to `https://spankbang.com/<id>/video/x`; this redirects
   to the current `/video/<slug>` page and works for `/embed/` and `/play/`.
2. Fetch the desktop page with `impersonate=True`.
3. Read the current `var stream_data = {...}` JavaScript object:
   `m3u8`/`m3u8_<quality>` for HLS, `240p`..`1080p`/`4k` for direct MP4,
   `length`, `cover_image`, and `thumbnail`.
4. If `stream_data` is absent, fall back to legacy `stream_url_*`,
   `<source>` in `#main_video_player`, then `POST /api/videos/stream` with the
   page's `data-streamkey`.
5. Read title, description, owner/channel, upload date (`<time datetime>`),
   view count (`window.viewCount`), tags and RTA age limit from the page.

The extractor raises a clear "video is not available" error for removed pages.

## Tests

```bash
python3 -m pytest spankbang/tests -q
```

# XNXX yt-dlp plugin

Local yt-dlp extractor for **xnxx.com**.

## Files

| Path | Purpose |
| --- | --- |
| `yt_dlp_plugins/extractor/xnxx.py` | `XNXXIE` override plus `XNXXEmbedIE`. |
| `tests/test_xnxx_yt_dlp.py` | Offline tests (monkeypatched downloads and recorded fixtures). |
| `tests/fixtures/ytdlp_*.html`, `tests/fixtures/ytdlp_getvideo.json` | Current video/embed pages and player JSON. |

The existing Stash scraper (`xnxx.yml` and `xnxx_scraper.py`) is unchanged and
independent of this plugin.

## Install

Put this folder's `yt_dlp_plugins` package in a yt-dlp plugin root:

```bash
mkdir -p ~/.config/yt-dlp/plugins/xnxx
cp -r yt_dlp_plugins ~/.config/yt-dlp/plugins/xnxx/
```

Then point yt-dlp at the root that contains the site folder:

```bash
yt-dlp --plugin-dirs ~/.config/yt-dlp/plugins '<url>'
```

## Why it exists

The bundled extractor still looks for the old `setVideoUrl*` / `setVideoHLS`
calls and reports `No video formats found!`. Current pages create:

```js
var html5player = new HTML5Player('html5video', '8645483', {...});
html5player.setEncodedIdVideo('55awb78');
```

and fetch the stream URLs from:

```text
GET https://www.xnxx.com/html5player/getvideo/<encoded id>/<cdn id>
```

which returns `hls`, `mp4_high` and `mp4_low`.

## Extraction path

1. Normalise any input (including `/embedframe/<id>`) to
   `https://www.xnxx.com/video-<id>/x`; the site redirects to the current slug.
2. Prefer inline `setVideoHLS` / `setVideoUrlLow` / `setVideoUrlHigh` when the
   saved page has them (embed frames still do).
3. Otherwise call `/html5player/getvideo/<encoded id>/<cdn id>`.
4. Fall back to the JSON-LD `contentUrl` direct MP4 if the player endpoint is
   unavailable.
5. Read metadata from JSON-LD (`VideoObject`), `window.xv.conf` (`data` and
   `dyn`), the HTML5 player metadata, and the vote/comment markup.

`XNXXEmbedIE` is a sibling regular extractor for `/embedframe/<id>` and the
`xnxx.es` / `xnxx.gold` mirrors. A plugin override only replaces the bundled
extractor after its URL regex matches, so those URL families need a separate
class.

## Tests

```bash
python3 -m pytest xnxx/tests/test_xnxx_yt_dlp.py -q
# or all xnxx tests, including the Stash scraper
python3 -m pytest xnxx/tests -q
```

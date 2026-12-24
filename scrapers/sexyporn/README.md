# SexyPorn extractor

yt-dlp extractor package for **sxyprn.com** (SexyPorn) post pages.

## Files

| File | Purpose |
| --- | --- |
| `yt_dlp_plugins/extractor/sexyporn.py` | yt-dlp plugin (`SexyPornIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and extractor tests. |

The package ships an extractor only; the site has no Stash scraper actions.

## yt-dlp

`SexyPornIE` handles `https://sxyprn.com/post/<id>.html` (with or without
`www`, tracking query strings such as `?sk=...`, or a fragment). The page's
hidden `.vidsnfo` entry stores the stream path in an obfuscated form that the
site's JavaScript decodes by shifting a numeric segment and adding a
Base64 token derived from the page host and two digit sums. The plugin
reproduces that decoding in Python and returns the resulting `/cdn8/.../*.vid`
URL, which redirects to the direct MP4 on the site's CDN.

The extractor returns:

- id, cleaned title (hashtags removed), description when distinct from title,
  duration, upload date and thumbnail;
- the post's tags, linked performers and studio/subcategory, using the post
  author as the uploader when no studio is listed;
- a single `source` MP4 format with height, bitrate and file size when the
  page's video info block supplies them (`format_note` such as `HD 720p`);
- `age_limit` 18.

yt-dlp's bundled extractor list classifies `sxyprn.com` as an unsupported
piracy site. Installing this package registers `SexyPornIE` ahead of that
entry, so the post is handled by the plugin instead of being rejected.

```sh
yt-dlp --simulate 'https://sxyprn.com/post/<id>.html'
```

## Proxy

yt-dlp honours the standard `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY`
variables (and lowercase forms) and the `--proxy` option; no site-specific
proxy setting is required.

## Tests

```sh
python3 -m pytest tests/
```

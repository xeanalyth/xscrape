# Sex.com scraper

Stash metadata scraper and yt-dlp extractor for **sex.com**, a Next.js adult
video site.

## Files

| File | Purpose |
| --- | --- |
| `sexcom.yml` | Stash script scraper definition. |
| `sexcom_scraper.py` | Scene, search and performer parsing plus the auto-suggest lookup. |
| `yt_dlp_plugins/extractor/sexcom.py` | yt-dlp extractor for the CloudFront-signed HLS stream. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser, package and extractor tests. |

## Stash actions

- `sceneByURL` — `/en/videos/<id>` scene pages (any two-letter locale path is
  also accepted by the parser).
- `sceneByName` — `/en/videos?search=<text>` search results.
- `sceneByQueryFragment` — selected search result URL, or a title search.
- `sceneByFragment` — downloader filename title search.
- `performerByURL` — `/en/pornstars/<id>` profiles.
- `performerByName` — `/portal/api/auto-suggest` performer suggestions.
- `performerByFragment` — performer URL, or a name lookup via auto-suggest.

Scene pages supply the title, canonical URL, artwork, duration, publication
date, channel studio, performers, categories/tags and search-card fields from
schema.org `VideoObject` JSON-LD and the React flight payload. Performer pages
supply the name, URL, image, biography, gender, birthdate, country, ethnicity,
hair/eye colour, height, weight and tattoo/piercing flags. Final scene and
performer results embed artwork as a `data:` URI through the shared
`xscrape_common.images` helper; search actions keep lightweight cards.

## Media

Scene pages request a CloudFront-signed HLS master playlist at
`https://videos2.sex.com/<id>/video.m3u8`; the page's flight payload carries
the short-lived `CloudFront-Key-Pair-Id`, `CloudFront-Signature` and
`CloudFront-Policy` cookies needed for the variant playlist. The bundled yt-dlp
extractor reads those cookies and the playback metadata from the scene page,
then returns the HLS formats with the cookies and a sex.com Referer. A `preview`
MP4 is used only when the full HLS cannot be extracted. `install.sh` merges the
extractor into the shared `xscrape` plugin tree. There is no bundled official
sex.com extractor.

## Proxy support

The script and extractor honour `SEXCOM_PROXY` and the standard
`HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower case), use
`curl` when a proxy is configured, and respect standard `NO_PROXY` bypasses.

## Tests

```sh
python3 -m pytest tests/
```

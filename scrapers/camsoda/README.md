# camsoda.com scraper

Stash scene and performer metadata for **camsoda.com**, with a yt-dlp plugin
for free recorded clips and free exclusive videos.

## Files

| File | Purpose |
| --- | --- |
| `camsoda.yml` | Stash script scraper. |
| `camsoda_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/camsoda.py` | yt-dlp plugins (`CamsodaVideoIE`, `CamsodaClipIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Stash actions

Scene actions:

- `sceneByURL` — recorded model clips at
  `/<model>/media/<slug>/<id>` and free exclusive videos at
  `/porn/video/<slug>`.
- `sceneByName` — searches `/search/video/<query>` for recorded clips and
  `/porn/search/<query>` for free exclusive videos.
- `sceneByFragment` / `sceneByQueryFragment` — reloads a scene URL when
  present, otherwise resolves the title from the site search.

Performer actions:

- `performerByURL` — live model profiles at `/<model>` and free-video
  pornstar profiles at `/porn/pornstar/<slug>`.
- `performerByName` — searches `/search/<query>` for live models.
- `performerByFragment` — reloads a performer URL, or resolves a performer
  name through the model search.

Scene pages supply the title, artwork, upload date, duration, description when
present, performers and tags. Recorded model clips link their performer at
`/<model>`; free exclusive videos list every model and their tag labels. Live
model profiles supply the display name, image, bio/description, country, eye
and hair colour, aliases and tags. Pornstar profiles supply the display name,
bio, image and category labels.

## Media

The package ships yt-dlp extractors for the free recorded media:

- `/porn/video/<slug>` uses the public HLS manifest in the page state.
- `/<model>/media/<slug>/<id>` uses the direct/ HLS items when the clip is
  free. Token-priced clips expose only a preview and are reported as
  unavailable rather than downloaded.

Live cam rooms (`/<model>`) are already covered by yt-dlp's bundled
`CamsodaIE` extractor, which resolves the live stream from the public
`/api/v1/video/vtoken/<model>` endpoint. The local plugin only adds the
recorded clip and free-video pages.

## Search

Scene search requests both `/search/video/<hyphen-slug>` (recorded clips,
parsed from the `searchPage` JSON state) and `/porn/search/<space-encoded-term>`
(free exclusive videos, parsed from `freePorn.list.videoList`). Results are
merged and ranked by title similarity before limiting so an exact clip or
free-video match is not hidden by the other result set. Model search requests
`/search/<slug>` and parses the `userList` entries.

## Proxy

Proxy order: `--proxy`, `CAMSODA_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Limitations

- Paid or token-priced model clips are metadata-only. Only their public
  preview is mentioned in the page state; the full video requires tokens and
  is not downloaded.
- Live room metadata is the model profile; a live stream is not a Stash scene
  and is left to yt-dlp and the bundled live extractor.
- CamSoda is an adult site (18+). Respect its terms of service.

## Tests

```sh
python3 -m pytest scrapers/camsoda/tests -q
```

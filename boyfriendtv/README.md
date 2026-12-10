# BoyFriendTV scraper

Stash scene and performer metadata for **boyfriend.tv**, **boyfriendtv.in** and
the BoyFriendTV mirror domains (`bftv.tv`, `boyfriendtv.net`,
`boyfriendtv.org`, `boyfriendtv.fun`, `boyfriendfans.com`,
`boyfriendstar.com`, `boyfriendfan.com`).

The site publishes schema.org `VideoObject` JSON-LD on scene pages and a
`ProfilePage`/`Person` graph on pornstar pages. Scenes expose title, tags,
thumbnail, duration, upload date and performers; performers expose name, image,
height, eye colour, hair colour, ethnicity and circumcision. There is no
separate studio field on a scene page.

## Files

| File | Purpose |
| --- | --- |
| `boyfriendtv.yml` | Stash script scraper definition. |
| `boyfriendtv_scraper.py` | Standalone CLI and Stash script scraper. |
| `yt_dlp_plugins/extractor/boyfriendtv.py` | yt-dlp plugin (`BoyFriendTVIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parsing/action tests and recorded fixtures. |

## Age verification and proxies

BoyFriendTV enforces age verification for Australian and some other egresses
through [AgeVerif](https://api.ageverif.com/). From Australia the page shows
`Age Verification is required` and never includes the video JSON-LD. Cloudflare
may also challenge datacentre proxies with `Just a moment...`.

If you already verified in a browser, export the complete `Cookie` header and
set it for Stash or the CLI:

```sh
export BOYFRIENDTV_COOKIES='cf_clearance=...; age_verified=...; PHPSESSID=...'
```

The cookie must include the age-verification/`cf_clearance` values; the
`rta_terms_accepted` cookie alone is not enough. A residential proxy in a
country that does not require age verification also works:

```sh
export BOYFRIENDTV_PROXY='http://user:pass@host:port'
```

The standard `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower
case) are used when `BOYFRIENDTV_PROXY` is unset. `NO_PROXY` is honoured.
`curl_cffi` is used when installed; otherwise the scraper falls back to
`curl`/`urllib`.

## Actions

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes `/videos/<id>/<slug>/` and `/embed/<id>/` pages. |
| `sceneByName` | Searches `/searchgate/?q=...&contenttype=1`. |
| `sceneByQueryFragment` | Accepts a scene URL or a title. |
| `sceneByFragment` | Same inputs as `sceneByQueryFragment`. |
| `performerByURL` | Scrapes `/pornstars/<slug>/` and `/creators/<slug>/`. |
| `performerByName` | Searches `/searchgate/?q=...&contenttype=3`. |
| `performerByFragment` | Accepts a performer URL or a name. |

A miss or a blocked fetch returns `{}` (or `[]` for search actions) so Stash
batches continue; the CLI prints the underlying error to stderr.

## CLI

```bash
python3 boyfriendtv_scraper.py scene "https://www.boyfriendtv.in/videos/814614/white-bull-destroys-black-boy-hole/"
python3 boyfriendtv_scraper.py search "white bull"
python3 boyfriendtv_scraper.py performer "https://www.boyfriend.tv/pornstars/sean-duran-2045/"
python3 boyfriendtv_scraper.py batch urls.txt --out scenes.jsonl
```

## yt-dlp

The plugin reads the signed `<source>`/`sources` entries from the player and
returns MP4 and HLS formats. Because the URLs are signed per request, the
plugin always fetches the page first.

```bash
yt-dlp "https://www.boyfriendtv.in/videos/814614/white-bull-destroys-black-boy-hole/"
```

If the age gate is active, pass the same cookie jar you use in the browser:

```bash
yt-dlp --cookies cookies.txt "https://www.boyfriendtv.in/videos/814614/..."
```

## Tests

```bash
python3 -m pytest boyfriendtv/tests -q
```

Fixtures are archived scene, performer and search pages and the tests never
touch the network. The archived scene page is the full pre-gate markup used to
validate the JSON-LD and player parsing.

## Limitations

- Australian egresses hit the mandatory age-verification gate; a verified
  cookie or a non-gated proxy is required. The daily live harness runs through
  the shared NL proxy, which Cloudflare currently challenges with HTTP 403.
- Some mirror domains use the same markup; only the domains listed in the YAML
  are routed to this scraper.
- The site has no studio/channel field on a scene page and no group/gallery
  actions.

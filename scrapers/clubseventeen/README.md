# Club Seventeen scraper

Scene and gallery metadata for clubseventeen.com and clubsweethearts.com. Metadata-only studio package; full videos and photosets require a membership.

## Community check

Adopted from the community `ClubSeventeen` scraper. The YAML/XPath logic was rewritten as an xscrape script scraper using the current page markup; the community copy is disabled when this package is deployed.

## Files

| File | Purpose |
| --- | --- |
| `clubseventeen.yml` | Stash script scraper definition. |
| `clubseventeen_scraper.py` | Site entry point, parsers and Stash protocol. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser and Stash wiring tests. |

## Stash actions

- `sceneByURL`
- `galleryByURL`
- `sceneByFragment`
- `sceneByQueryFragment`

## Media

Full media is paid/member-only. Only public metadata and trailers are available, so this package is metadata-only and ships no yt-dlp extractor.

## Proxy

Honours `CLUBSEVENTEEN_PROXY` and the standard `HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY` (and lowercase) variables. `curl_cffi` browser impersonation is used when available.

## Access notes

The public site currently redirects scene and gallery paths to the age/member
landing page (`/verify/`). Both the legacy `video.php` / `photo.php` shapes and
the current `video-page.php?slug=` / `photo-page.php?slug=` shapes are routed;
set `CLUBSEVENTEEN_COOKIES` to a verified browser `Cookie` header when member
access is available.

## Tests

```sh
python3 -m pytest scrapers/clubseventeen/tests -q
```

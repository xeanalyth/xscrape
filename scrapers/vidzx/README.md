# VidZX scraper

Stash metadata scraper and yt-dlp extractor for **vidzx.org**.

## Files

| File | Purpose |
| --- | --- |
| `vidzx.yml` | Stash YAML scraper. |
| `vidzx_scraper.py` | Scene and performer JSON-API scraper used by the YAML script actions. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/vidzx.py` | yt-dlp extractor for watch and embed URLs. |
| `tests/` | Offline scene, performer and extractor tests. |

## Stash actions

- `sceneByURL` — `/video/<id>/<slug>/` pages.
- `sceneByName` — `/search?q=<text>` results.
- `sceneByFragment` / `sceneByQueryFragment` — a fragment URL, or a title
  lookup when the fragment has no URL.
- `performerByURL` — `/model/<slug>` profiles.
- `performerByName` — model lookup by name through the public model API and
  model index.
- `performerByFragment` — resolves a performer fragment URL or name with the
  same model lookup.

Scene fields come from the public `/api/v1/videos/<slug>` endpoint, with the
page's schema.org `VideoObject` JSON-LD as a fallback: title, date, image, code,
URL, details, duration, tags and a fixed `VidZX` studio.

Performer fields come from the public `/api/v1/models/<slug>` endpoint, with a
fallback to the server-rendered profile page. Available fields are name, profile
URL, image (avatar or cover URL when the site has one), bio/details, gender,
country, ethnicity, hair and eye colour, height, weight, measurements, fake
tits, tattoos, piercings and career start/end. Some models have a bio and stats;
most have no avatar, in which case the site only shows an initial. The API does
not expose aliases, so the performer fragment has no alias list.

Supported profile URL forms are `https://vidzx.org/model/<slug>` and
`/model/<slug>/` (with or without a trailing slash). Scene pages do not link
their models and the video API's `performers` list is always empty. The scene
scraper therefore resolves model names mentioned in the scene title or
description and attaches them only when the model API returns an exact name
match. **In practice this rarely fires on VidZX**: titles and descriptions are
anonymised ("Hot Babe Teases The Cameraman"), so most scenes have no model name
to resolve. The explicit performer actions still work normally.

## yt-dlp

The site is not KVS. yt-dlp's generic extractor reads the related-video
thumbnails as a playlist and returns no formats. The bundled extractor uses the
`VideoObject.contentUrl` direct MP4 instead. Embed URLs
(`/embed/<slug>`) are resolved through the page's canonical watch URL.

Install the extractor with the repository installer, then download:

```bash
./install.sh --no-stash
yt-dlp 'https://vidzx.org/video/<id>/<slug>/'
```

Proxy support follows the environment: `VIDZX_PROXY` overrides the standard
`HTTPS_PROXY` / `HTTP_PROXY` / `ALL_PROXY` variables. yt-dlp honours the
standard variables directly.

## Tests

```bash
python3 -m pytest tests/
```

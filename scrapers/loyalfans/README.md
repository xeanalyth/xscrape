# LoyalFans scraper

Metadata scraper for **loyalfans.com**, using the public JSON endpoints behind
the Angular SPA. No login or subscription is used; only public profile and
timeline data is read.

## Files

| File | Purpose |
| --- | --- |
| `loyalfans.yml` | Stash script-scraper definition. |
| `loyalfans_scraper.py` | Stash script scraper and CLI (`scene`, `performer`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parser tests. |

## Stash actions

- `sceneByURL` — `/<creator>/video/<post-slug>` and
  `/<creator>/post/<post-slug>`.
- `sceneByFragment`, `sceneByQueryFragment` — reuse the URL Stash passes in the
  fragment payload (the Scrape button and Scrape Orchestrator provide it).
- `performerByURL` — `/<creator>` public profile.

Scene fields: title, code (post slug), date, details (post text), poster,
duration, tags (post labels and hashtags), studio and performer (the creator).
Performer fields: name, profile URL, bio when public, avatar, and an alias when
the display name differs from the username.

## Endpoints

- `GET /api/v2/profile/star/<creator>/`
- `GET /api/v2/social/timeline/<creator>?limit=20&page=N` (limit 20 is the
  maximum; 24+ returns HTTP 400)

Both require a browser `User-Agent` plus `Referer`/`Origin` for the creator
page. Without them the API answers `403 You are not authorize to use this API!`.
The scraper sends these headers and follows pages until the requested post slug
is found (up to 8 pages).

## Limitations

- No `sceneByName` or `performerByName`: there is no public title/name search
  endpoint. `sceneByFragment` and `sceneByQueryFragment` read the scene URL from
  the fragment payload, so a title-only fragment returns `{}`.
- Paid, subscriber-only or DRM media is not fetched; only public post metadata
  and posters are returned.
- Poster URLs are signed and expiring, so Stash must download them at scrape
  time (it does).

## Proxy

`LOYALFANS_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`.

## Tests

```sh
python3 -m pytest -q
```

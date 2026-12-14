# pornbimbo.com scraper

Stash scene and performer metadata for **pornbimbo.com**, plus a yt-dlp
extractor.

PornBimbo runs Kernel Video Sharing (KVS), so the package uses the shared
`_xscrape_kvs` runtime and ships only a thin entry point, YAML and manifest.

## Files

| File | Purpose |
| --- | --- |
| `pornbimbo.yml` | Stash script scraper. |
| `pornbimbo_scraper.py` | Entry point into the shared KVS runtime. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline package and parser tests. |

## Install

Deploy with the repository installer, which adds `_xscrape_kvs` automatically:

```bash
./install.sh --stash-container stash --scrapers pornbimbo
```

Then reload the scraper index in Stash if the installer did not.

## Actions

Scene pages use `/video/<id>/<slug>` with an embed twin at `/embed/<id>`.
The package provides `sceneByURL`, `sceneByName`, `sceneByFragment` and
`sceneByQueryFragment`. Performer pages use `/models/<slug>/`, with
`performerByURL`, `performerByName` and `performerByFragment`.

Scene metadata comes from:

- the KVS `flashvars` block (title, categories, tags, artwork);
- the `Pornstars:` row when an upload names cast;
- the info tab's duration and relative submit date;
- the OpenGraph description.

Performer pages expose the display name, avatar, bio and a
`Country`/`City`/`Age`/`Height`/`Weight` list.

## Search

The site's search form submits to `/search/?q=<query>`. The pretty
`/search/<query>/` path answers HTTP 403 to direct requests, so the scraper
uses the query-string form. `sceneByName` goes through the shared
`search_images_scraper.py` wrapper so image results are stripped.

## yt-dlp extractor

The shared KVS plugin provides `PornBimboIE` and resolves the free 480p and
720p MP4 sources from `flashvars`. Install extractors with:

```bash
./install.sh --no-stash
```

Then:

```bash
yt-dlp "https://pornbimbo.com/video/<id>/<slug>"
```

The media server requires the page as `Referer`, which the extractor sends.

## Proxy

Proxy order: `KVS_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper or
lower case), with `NO_PROXY` honoured. SOCKS proxies go through `curl`.

## Limitations

- The site does not publish an exact upload timestamp, only a relative
  "N/A years ago" value; the date is therefore approximate.
- Uploads that name no cast expose no performer links, so those scenes return
  tags only.
- The "Video sponsored by" line is an advertising partner, not the content
  studio, so no studio is returned.
- PornBimbo is an adult site (18+). Respect its terms of service.

# Kink package

Stash script scraper for `kink.com`, `kinkmen.com` and `kinktrans.com`.

## Contents

| Path | Purpose |
| --- | --- |
| `kink.yml` | Stash script scraper definition. |
| `kink_scraper.py` | Scene, performer, search and fragment parsing. |
| `manifest` | Stash package manifest. |
| `tests/` | Manifest and script tests against saved/synthetic pages. |

## Why this local scraper exists

The previous `Kink.yml` defines `sceneByFragment` but not
`sceneByQueryFragment`. Stash uses `sceneByQueryFragment` for a scene
fragment scrape, so a call fails with:

```text
scraper operation not supported
```

This package defines both actions. It also updates the scene selectors for the
current site:

* title and date come from the page / `VideoObject` JSON-LD, the current
  markup fall back to the shoot page metadata and embedded tracking payload;
* the scene code comes from the canonical shoot URL when the old `data-shootid`
  attribute is absent;
* performers come from the `shoots-performers-link` anchors, preferring the
  uncensored names in the tracking payload when present;
* studio name and URL come from the channel link;
* the full scene runtime comes from the page clock rather than the trailer
  `VideoObject` duration;
* tags come from the scene's `index-macros-link` category row (or the tracking
  payload fallback) and the slug→label map, so navigation/footer tag links are
  not attached to the scene.

`sceneByName` searches `/shoots?q=`. The scene actions use `kink_scraper.py`,
which accepts a selected scene URL, a shoot id, a title, or a downloader
filename. If the filename contains an id (for example `Title (12345).mp4` or
`12345_title.mp4`) it fetches that shoot directly; otherwise it searches
`/shoots?q=`, picks the best title match and fetches the full scene.

`performerByURL`, `performerByName` and `performerByFragment` use the same
script against `/model/` pages and `/models?q=` search results. The model search
parser skips the global featured-model rail and navigation links so results
match the query.

The package manifest advertises default filename trigger words (`Kink`,
`KinkMen`, `KinkTrans` and their spaced forms) through
`metadata.trigger_words`, with `metadata.category: network` and
`metadata.preferred_phase: 2`.

## Proxy / age gate

Kink sits behind Cloudflare and an age gate. The script sends the
`age_gate_accepted` cookie and uses `curl_cffi` for TLS impersonation when
needed. It honours `KINK_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY`
(upper or lower case). Stash exports its proxy environment to scraper scripts,
so no proxy URL is hard-coded.

## Tests

The tests load saved scene/search pages and synthetic performer markup and
exercise the parsers with `lxml`; they make no network requests.

## yt-dlp plugin

`yt_dlp_plugins/extractor/kink.py` handles shoot URLs on `kink.com`,
`kinkmen.com` and `kinktrans.com`. It reads the `VideoObject` JSON-LD and the
`data-setup` player block, emitting the free 1080p SFW trailer for signed-out
visitors and every `video.sources` quality when the session is entitled. Scene
title, description, date, cast and tag ids are written too.

The extractor sends `age_gate_accepted=1`; it does not supply member cookies,
so a normal run gets the trailer and prints a warning. Pass cookies via
yt-dlp's `--cookies` option to download full scenes from an entitled account.
The SKU/trailer URL is `cdnp.kink.com`, which does not need the site proxy.

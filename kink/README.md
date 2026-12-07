# Kink package

Stash XPath scraper for `kink.com`, `kinkmen.com` and `kinktrans.com`.

## Contents

| Path | Purpose |
| --- | --- |
| `kink.yml` | Stash XPath/script scraper definition. |
| `kink_scraper.py` | Fragment scraper (URL, code, title or filename). |
| `manifest` | Stash package manifest. |
| `tests/` | Manifest, XPath and script tests against saved pages. |

## Why this local scraper exists

The previous `Kink.yml` defines `sceneByFragment` but not
`sceneByQueryFragment`. Stash uses `sceneByQueryFragment` for a scene
fragment scrape, so a call fails with:

```text
scraper operation not supported
```

This package defines both actions. It also updates the scene selectors for the
current site:

* title and date come from the page / `VideoObject` JSON-LD rather than the
  removed `data-setup` attribute;
* performers come from the `shoots-performers-link` anchors;
* studio name and URL come from the channel link;
* tags still use the `/tag/<slug>` links and the old slug→label map.

`sceneByName` searches `/shoots?q=` through XPath. The two fragment actions
use `kink_scraper.py`, which accepts a selected scene URL, a shoot id, a
title, or a downloader filename. If the filename contains an id (for example
`Title (12345).mp4` or `12345_title.mp4`) it fetches that shoot directly;
otherwise it searches `/shoots?q=`, picks the best title match and fetches the
full scene.

## Proxy / age gate

Kink sits behind Cloudflare and an age gate. The YAML scraper sends the
`age_gate_accepted` cookie and uses `useSurf` for TLS impersonation. The
script uses `KINK_PROXY`, then `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` (upper
or lower case), plus the same age cookie, and falls back to `curl_cffi` for a
TLS challenge. Stash exports its proxy environment to scraper scripts, so no
proxy URL is hard-coded.

## Tests

The tests load a saved scene page and search page and exercise the selectors
with `lxml`; they make no network requests.

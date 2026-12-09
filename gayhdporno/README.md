# GayHDPorno scraper

Stash metadata scraper for **gayhdporno.com**.

## Files

| File | Purpose |
| --- | --- |
| `gayhdporno.yml` | Stash YAML scraper. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline XPath/fixture tests. |

## Stash actions

- `sceneByURL` — `/videos/<slug>-<encoded-id>.html` pages.
- `sceneByName` — `/se/?query=<text>` search results.
- `sceneByQueryFragment` — selected search result URL.

Scene fields come from the page's OpenGraph/Yandex metadata: title, date,
image, code, URL, tags and a fixed `GayHDPorno` studio. Duration is present in
the page metadata but Stash's XPath scene schema does not expose a Duration
field, so it is not returned. The site has no performer/profile pages, so no
performer actions are provided.

## yt-dlp

The page exposes a direct MP4 `<source>`. yt-dlp's generic HTML5 extractor
resolves it without a custom plugin.

## Proxy

No site-specific proxy setting. The scraper runs through Stash's normal proxy
environment.

## Tests

```sh
python3 -m pytest -q
```

# kinkyfamily scraper

Stash metadata scraper for **kinkyfamily.com** (metadata-only; no yt-dlp extractor).

## Contents

| Path | Purpose |
| --- | --- |
| `kinkyfamily.yml` | Stash script scraper definition. |
| `kinkyfamily_scraper.py` | Embedded selectors and `--stash` CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline package tests. |

## Community check

Adopted from the community scraper `kinkyfamily` as a script scraper rewrite. The original XPath/JSON mappings are compiled into the Python entry point and executed by the shared xscrape runtime; no community YAML or `py_common` module is shipped. Deploying the package disables the community copy through `supersedes.community`.

## Stash actions

- `sceneByURL`
- `sceneByFragment`
- `sceneByQueryFragment`

Missing fragments and searches return `{}` or `[]` rather than `null`.

## Trigger words

The manifest `metadata.trigger_words` list advertises the default filename keywords for Scrape Orchestrator.

## Index discovery

`kinkyfamily_scraper.py --index` lists content links from the index URL declared in the manifest.

## Proxy and media

Requests honour the standard `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` environment variables (upper and lower case), the `KINKYFAMILY_PROXY` override, and the standard no-proxy exclusions. Full media is not downloaded by this metadata package.

## Tests

```sh
python3 -m pytest scrapers/kinkyfamily/tests -q
```

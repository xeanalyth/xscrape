# Aussie Fellatio Queens scraper

Stash metadata scraper for **aussiefellatioqueens.com** (metadata-only; no yt-dlp extractor).

## Contents

| Path | Purpose |
| --- | --- |
| `aussiefelatioqueens.yml` | Stash script scraper definition. |
| `aussiefelatioqueens_scraper.py` | Standalone site parser and `--stash` CLI. |
| `manifest` | Stash package manifest. |
| `tests/` | Offline package tests. |

## Community check

Adopted from the community scraper `AussieFelatioQueens` as a script scraper rewrite. Implemented as a standalone Python script scraper with explicit site-specific parsing and the `--stash` protocol; no community YAML, generic selector interpreter or `py_common` module is shipped. Deploying the package disables the community copy through `supersedes.community`.

## Stash actions

- `sceneByURL`
- `sceneByFragment`
- `sceneByQueryFragment`

Missing fragments and searches return `{}` or `[]` rather than `null`.

## Trigger words

The manifest `metadata.trigger_words` list advertises the default filename keywords for Scrape Orchestrator.

## Index discovery

`aussiefelatioqueens_scraper.py --index` lists content links from the index URL declared in the manifest.

## Proxy and media

Requests honour the standard `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` environment variables (upper and lower case), the `AUSSIEFELATIOQUEENS_PROXY` override, and the standard no-proxy exclusions. Full media is not downloaded by this metadata package.

## Tests

```sh
python3 -m pytest scrapers/aussiefelatioqueens/tests -q
```

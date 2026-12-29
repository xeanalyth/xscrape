# Female Submission scraper

Stash metadata scraper and yt-dlp extractor for **femalesubmission.com**, a
Gamma/Adult Time series freetour.

The freetour is a single-page app. Its public Algolia index carries the full
scene metadata (title, description, date, duration, categories, actors, images
and trailer URLs), so this package does not parse the SPA markup. Scene
searches and profiles are filtered to the Female Submission catalogue, and the
studio is mapped to Female Submission with Adult Time Originals as its parent.

Female Submission has its own dedicated package. The Adult Time package no
longer claims `femalesubmission.com` URLs, so only this package answers for the
site.

## Community check

No covering community scraper was found in the installed community tree or
the quarantined backup.

## Files

| File | Purpose |
| --- | --- |
| `femalesubmission.yml` | Stash script scraper definition. |
| `femalesubmission_scraper.py` | Scene/performer API parser, CLI and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/femalesubmission.py` | yt-dlp extractor for the free public trailers. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/en/video/<site>/<slug>/<clip-id>` and `/en/video/<clip-id>`.
- `sceneByName` — Algolia `all_scenes` search filtered to Female Submission.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.
- `performerByURL`, `performerByName`, `performerByFragment` — Algolia
  `all_actors_latest_desc` profiles associated with Female Submission.

Scene fields include title, date, duration, image, details, studio, performers
(with profile URLs) and categories/tags. Performer fields include name, image,
profile URL, gender, aliases and physical attributes when the index has them.
The site exposes no photo or movie routes, so gallery and group actions are
not declared.

## yt-dlp

Full scenes are members-only. The plugin returns the free public trailer
qualities (160p through 4k) and labels each format `Free public trailer`.

```sh
yt-dlp 'https://www.femalesubmission.com/en/video/<site>/<slug>/<id>'
```

## Proxy

`FEMALESUBMISSION_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY` (upper
or lower case). SOCKS URLs are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest scrapers/femalesubmission/tests -q
```

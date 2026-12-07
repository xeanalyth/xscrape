# kinkytom.com scraper

Stash scene and performer metadata, a yt-dlp extractor and a standalone Python
CLI/script scraper for **kinkytom.com**.

## Files

| File | Purpose |
| --- | --- |
| `kinkytom.yml` | Stash script scraper. |
| `kinkytom_scraper.py` | Standalone CLI, batch tool and Stash script scraper. |
| `yt_dlp_plugins/extractor/kinkytom.py` | yt-dlp plugin (`KinkyTomIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline unit tests and fixtures. |

## Install the Stash scraper

1. Copy `kinkytom.yml` and `kinkytom_scraper.py` into your Stash scrapers
   directory (normally `~/.stash/scrapers/`).
2. In Stash: **Settings → Metadata Providers → Reload scrapers**.
3. Scrape a scene from `https://www.kinkytom.com/<YYYYMMDD>/<slug>`, or a
   performer from `/model/<hash>/<slug>`.

Scene pages publish a schema.org `VideoObject` graph with the title,
description, duration, release date, performers, studio and direct MP4 URL.
Model pages expose a profile image, biography and aliases.

## Install the yt-dlp plugin

```bash
mkdir -p ~/.config/yt-dlp/plugins/kinkytom
ln -sfn "$PWD/yt_dlp_plugins" \
  ~/.config/yt-dlp/plugins/kinkytom/yt_dlp_plugins
```

Then:

```bash
yt-dlp "https://www.kinkytom.com/20261201/early-christmas-gift-exchange-melia-avelin-dicked-down-by-enzo-east"
```

The plugin returns the page's direct MP4 source.

## Standalone CLI

```bash
python3 kinkytom_scraper.py scene \
  "https://www.kinkytom.com/20261201/early-christmas-gift-exchange-melia-avelin-dicked-down-by-enzo-east"
python3 kinkytom_scraper.py model \
  "https://www.kinkytom.com/model/mhkmlfkkxg/melia-avelin"
python3 kinkytom_scraper.py models "Melia Avelin"
python3 kinkytom_scraper.py search "Early Christmas Gift Exchange"
python3 kinkytom_scraper.py batch urls.txt --out scenes.jsonl
```

## Proxy

Proxy order: `--proxy`, `KINKYTOM_PROXY`, `HTTPS_PROXY`, `HTTP_PROXY`,
`ALL_PROXY` (upper or lower case). `NO_PROXY` is honoured for environment
proxies. `curl` handles HTTP(S) and SOCKS proxies.

## Tests

```bash
python3 -m pytest -q
```

The tests use recorded pages in `tests/fixtures/` and never touch the network.

## Limitations

- Kinky Tom's live search is a CSRF-protected AJAX endpoint. Scene name search
  falls back to the latest-videos feed, so it covers recent releases rather
  than the full archive.
- Model URLs include an opaque hash. Performer name search uses the site's
  popular/new model index; for older models, paste the model page URL.
- Kinky Tom is an adult site (18+). Respect its terms of service.

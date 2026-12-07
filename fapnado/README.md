# FapNado

Stash script scraper and yt-dlp extractor for [fapnado.xxx](https://www.fapnado.xxx).

## What it extracts

- **Scenes:** title, details, date, duration, thumbnail, studio, performers,
  categories and tags.
- **Performers:** name and canonical model URL.
- **yt-dlp:** the 360p and HD MP4 sources, clean title, cast, categories and
  tags.

Fapnado scene pages carry a schema.org `VideoObject` JSON-LD block plus an HTML
panel with `Models:`, `Categories:`, `Tags:` and `Sponsored by:` links. The
player sources are added by an inline script as direct MP4 URLs.

## Install

For Stash, copy `fapnado.yml` and `fapnado_scraper.py` into the same scrapers
directory, then reload scrapers.

For yt-dlp, install the plugin directory with:

```bash
mkdir -p ~/.config/yt-dlp/plugins/fapnado
ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/fapnado/yt_dlp_plugins
```

## CLI

```bash
python3 fapnado_scraper.py scene 116610
python3 fapnado_scraper.py scene https://www.fapnado.xxx/videos/116610/x/
python3 fapnado_scraper.py search "after party foursome"
python3 fapnado_scraper.py performer https://www.fapnado.xxx/models/karlee-grey/
```

Proxy selection is `FAPNADO_PROXY`, then `HTTPS_PROXY` / `HTTP_PROXY` /
`ALL_PROXY` (upper or lower case). SOCKS proxies are routed through `curl`.

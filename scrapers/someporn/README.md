# Some.Porn

Stash script scraper and yt-dlp extractor for [some.porn](https://some.porn).

## What it extracts

- **Scenes:** title, details, date, duration, thumbnail, URL, studio (channel),
  performers and categories/tags.
- **Performers:** name, canonical URL and avatar.

Some.Porn has straight, gay and shemale sections. Scene URLs stay under
`/video/`, while performer URLs are `/pornmodels/`, `/gay/pornmodels/` or
`/shemale/pornmodels/`; all three are handled.

## Sources

- Scene pages expose a schema.org `VideoObject` JSON-LD block.
- Cast and categories are regular links in the page.
- Title search is `https://some.porn/?search=<query>`.
- Performer name search uses `https://some.porn/suggestion?term=<query>`,
  which returns matching models with avatars.

## Install

Copy `someporn.yml` and `someporn_scraper.py` into the Stash scrapers folder
(usually next to the other script scrapers), then reload scrapers.

No third-party Python packages are required. Proxy selection is
`SOME_PORN_PROXY`, then `HTTPS_PROXY` / `HTTP_PROXY` / `ALL_PROXY` (upper or
lower case). SOCKS proxies are routed through `curl`.

## CLI

```bash
python3 someporn_scraper.py scene 329328
python3 someporn_scraper.py search "test"
python3 someporn_scraper.py performer natasha-nice
python3 someporn_scraper.py performers "lana"
python3 someporn_scraper.py batch urls.txt --out scenes.jsonl
```

## yt-dlp

The plugin lives in `yt_dlp_plugins/extractor/someporn.py`. Install it with:

```bash
mkdir -p ~/.config/yt-dlp/plugins/someporn
ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/someporn/yt_dlp_plugins
```

The video source is an HLS playlist
(`https://s.cdn3x.com/get-playlist?id=<id>&q=720p`) taken directly from the
watch page's `<source>` tag.

The CDN is occasionally flaky. Playlist fetches that fail with 403/404/429,
a 5xx, or a timeout are retried up to 3 times, with 5s and 15s backoff.

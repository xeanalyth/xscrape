# Stiefmutter

Stash metadata scraper and local yt-dlp extractor for
[stiefmutter.com](https://www.stiefmutter.com/), a white-label Aylo/YouPorn
tube.

## URL pattern

Only the numeric id form is served (a slug after the id returns 404):

```
https://www.stiefmutter.com/watch/<id>/
https://www.stiefmutter.com/embed/<id>/
https://en.stiefmutter.com/watch/<id>/      # English language alias
https://stiefmutter.com/watch/<id>/         # redirects to www
```

The player block is the usual YouPorn `playervars` object. Its
`mediaDefinitions` entries are `remote` JSON endpoints:

```
https://www.stiefmutter.com/media/hls/?s=...
https://www.stiefmutter.com/media/mp4/?s=...
```

Each endpoint returns a JSON array of signed HLS master playlists or MP4 files
(240p, 480p, 720p, 1080p in the live sample). The yt-dlp plugin follows those
endpoints and exposes both HLS and MP4 formats.

## Stash

Install `stiefmutter.yml`, `stiefmutter_scraper.py` and `manifest` together.
The script supports these actions:

- `sceneByURL`
- `sceneByName`
- `sceneByFragment`
- `sceneByQueryFragment`
- `performerByURL`
- `performerByName`
- `performerByFragment`

Scene output includes title, URL, image, duration, date, studio (for channel
uploads), performers (tagged pornstars and the model uploader when applicable)
and tags (categories + porntags). The site does not publish scene descriptions,
so `details` is only emitted if a real description block appears. Performer
output includes name, URL, image, bio as `details`, aliases, birthdate,
ethnicity, country, eye/hair colour, height (cm), measurements, breast type,
years active, tattoos, piercings and gender when the profile exposes them.

Standalone CLI:

```sh
python3 stiefmutter_scraper.py scene https://en.stiefmutter.com/watch/285441231/
python3 stiefmutter_scraper.py search "TouchMyWife mature"
python3 stiefmutter_scraper.py performer https://en.stiefmutter.com/pornstar/abella-danger/
```

Stash protocol:

```sh
printf '%s' '{"url":"https://en.stiefmutter.com/watch/285441231/"}' \
  | python3 stiefmutter_scraper.py --stash sceneByURL
```

## Geo-blocking and proxies

The site blocks some regions. From Australia, for example, every watch URL
redirects to a registration/age notice on the homepage. The scraper reports this
explicitly instead of returning empty metadata.

Set a proxy in an allowed region with `STIEFMUTTER_PROXY`, `HTTPS_PROXY`,
`HTTP_PROXY` or `ALL_PROXY`, or pass `--proxy`. SOCKS URLs are normalised to
`socks5h://` so DNS is resolved by the proxy, and proxied requests use `curl`.
`curl_cffi` is optional and used only as a TLS-impersonation fallback when a
direct request is challenged.

## yt-dlp

The plugin lives at `yt_dlp_plugins/extractor/stiefmutter.py`. Copy it into a
yt-dlp plugin root:

```sh
mkdir -p ~/getdown/plugins/stiefmutter
cp -r yt_dlp_plugins ~/getdown/plugins/stiefmutter/
```

Then point yt-dlp at the root that contains the site folder:

```sh
~/getdown/.venv/bin/yt-dlp --plugin-dirs ~/getdown/plugins --skip-download \
  'https://en.stiefmutter.com/watch/285441231/'
```

Confirm it was loaded:

```sh
~/getdown/.venv/bin/yt-dlp --verbose --simulate '<stiefmutter url>' 2>&1 \
  | grep 'Extractor Plugins'
# [debug] Extractor Plugins: ... StiefmutterIE
```

The getdown daemon loads plugins only at startup. After installing or updating
this plugin, restart the daemon. Otherwise the generic extractor handles the
URL: it follows the watch page's `/embed/<id>/` iframe and the log shows
`Unsupported URL: https://www.stiefmutter.com/embed/<id>/` even though this
plugin supports that URL.

## Tests

```sh
python3 -m pytest stiefmutter/tests -q
```

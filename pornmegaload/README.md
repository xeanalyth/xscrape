# PornMegaload

Stash script scraper and yt-dlp extractor for Porn Mega Load and the Score
Group network.

## Covered sites

`pornmegaload.com`, `scoreland.com`, `scoreland2.com`, `scoreclassics.com`,
`scorevideos.com`, `18eighteen.com`, `40somethingmag.com`, `50plusmilfs.com`,
`60plusmilfs.com`, `analqts.com`, `bootyliciousmag.com`, `legsex.com`,
`naughtymag.com`, `xlgirls.com`.

The sites share the same server-rendered layout; scene and model path prefixes
vary per site, so the parser keys off the shared markup.

## Stash

Copy `pornmegaload.yml`, `pornmegaload_scraper.py` and `manifest` into a Stash
scraper directory.  Actions:

* `sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`
* `performerByURL`, `performerByName`, `performerByFragment`

## yt-dlp

```sh
mkdir -p ~/.config/yt-dlp/plugins/pornmegaload
ln -s "$PWD/yt_dlp_plugins" \
  ~/.config/yt-dlp/plugins/pornmegaload/yt_dlp_plugins
```

The extractor returns the free trailers published on the tour page.

## Notes

The network sets a `tsg_verified` cookie from a small JavaScript challenge.
The scraper sends the cookie directly, so no browser is needed.  `socks5://`
proxies are normalised to `socks5h://`, and SOCKS requests use `curl`.

Run the tests with:

```sh
python3 -m pytest pornmegaload/tests -q
```

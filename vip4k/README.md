# VIP4K

Stash script scraper and yt-dlp extractor for the VIP4K network.

## Covered sites

`vip4k.com`, `black4k.com`, `bride4k.com`, `bufu.xxx`, `cuck4k.com`,
`daddy4k.com`, `debt4k.com`, `dyke4k.com`, `fist4k.com`, `hunt4k.com`,
`ignore4k.com`, `loan4k.com`, `mature4k.com`, `mommy4k.com`, `noir4k.com`,
`old4k.com`, `pie4k.com`, `pinhole.xxx`, `rim4k.com`, `serve4k.com`,
`shame4k.com`, `sis.porn`, `stuck4k.com`, `swap4k.com`, `tutor4k.com`.

Member sites use several templates (`player-description`, `player-info`,
`video-full`, `video-details`, `player-item`); the parser handles all of them.

## Stash

Copy `vip4k.yml`, `vip4k_scraper.py` and `manifest` into a Stash scraper
directory.  Actions:

* `sceneByURL`, `sceneByName`, `sceneByFragment`, `sceneByQueryFragment`
* `performerByName`, `performerByFragment`

The tour has no public performer profile pages, so there is no
`performerByURL`.  It does publish a paginated A-Z model index at
`/en/models/name`; name/fragment lookup binary-searches that index and returns
the model name and photo.  Model names on a scene are still returned as
performers.

## yt-dlp

```sh
mkdir -p ~/.config/yt-dlp/plugins/vip4k
ln -s "$PWD/yt_dlp_plugins" ~/.config/yt-dlp/plugins/vip4k/yt_dlp_plugins
```

The extractor returns the free trailer formats.  Pages that are members-only
and have no free trailer raise a normal "no formats" extractor error.

## Notes

VIP4K's main template does not publish the full scene duration in the page
markup.  The Stash scraper recovers it from the site's search result card; the
yt-dlp extractor does the same when the page has no duration.

Run the tests with:

```sh
python3 -m pytest vip4k/tests -q
```

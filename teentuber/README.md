# TeenTuber scraper

Stash metadata scraper and yt-dlp extractor for **teentuber.xxx**.

## Files

| File | Purpose |
| --- | --- |
| `teentuber.yml` | Stash script scraper definition. |
| `teentuber_scraper.py` | Scene parser, CLI, batch tool and Stash protocol. |
| `manifest` | Stash package manifest. |
| `yt_dlp_plugins/extractor/teentuber.py` | yt-dlp extractor for the JSON-LD MP4. |
| `tests/` | Offline parser and manifest tests. |

## Stash actions

- `sceneByURL` — `/v-nook/<id>/<slug>`, `/v/<id>/<slug>` and `/embed/<id>/`.
- `sceneByName` — uses `/teen?hl=en&skey=<query>`.
- `sceneByQueryFragment` — fetches the selected result or title lookup.
- `sceneByFragment` — cleans a filename, searches, then fetches the best match.

Scene fields include title, date, duration, image, details, tags and code.
The site does not expose performer pages, so only scene actions are provided.

## yt-dlp

The plugin reads the schema.org `VideoObject` and returns its direct signed MP4
`contentUrl`.

```sh
yt-dlp 'https://www.teentuber.xxx/v-nook/601548/daddy-i-want-you-to-fuck-your'
```

## Proxy

`TEENTUBER_PROXY`, then `HTTPS_PROXY`, `HTTP_PROXY` or `ALL_PROXY`. SOCKS URLs
are normalised to `socks5h://` / `socks4a://`.

## Tests

```sh
python3 -m pytest -q
```

## Performer catalogue

None. `/pornstars`, `/models`, `/actors` and `/channels` return 404/410, and
scene pages carry no model links or cast data, so there is no performer route
or name index to scrape.

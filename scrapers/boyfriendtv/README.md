# BoyFriendTV scraper

Stash scene and performer metadata for **boyfriend.tv**, **boyfriendtv.in**,
**boyfriendtv.com** and the BoyFriendTV mirror domains (`boyfriendtv3.com`,
`bftv.tv`, `bftv.gay`, `boyfriendtv.net`, `boyfriendtv.org`,
`boyfriendtv.fun`, `boyfriendtv.im`, `boyfriendtv.xyz`, `boyfriendtv.xxx`,
`boyfriendtv.info`, `boyfriendtv.me`, `boyfriendtv.ws`,
`boyfriendfans.com`, `boyfriendstar.com`, `boyfriendfan.com`).

The site publishes schema.org `VideoObject` JSON-LD on scene pages and a
`ProfilePage`/`Person` graph on pornstar pages. Scenes expose title, tags,
thumbnail, duration, upload date and performers; performers expose name, image,
height, eye colour, hair colour, ethnicity and circumcision. There is no
separate studio field on a scene page.

## Files

| File | Purpose |
| --- | --- |
| `boyfriendtv.yml` | Stash script scraper definition. |
| `boyfriendtv_scraper.py` | Standalone CLI and Stash script scraper. |
| `yt_dlp_plugins/extractor/boyfriendtv.py` | yt-dlp plugin (`BoyFriendTVIE`). |
| `manifest` | Stash package manifest. |
| `tests/` | Offline parsing/action tests and recorded fixtures. |

## Age verification and proxies

BoyFriendTV enforces age verification for Australian and some other egresses
through [AgeVerif](https://api.ageverif.com/). From Australia the page shows
`Age Verification is required` and never includes the video JSON-LD. Cloudflare
may also challenge datacentre proxies with `Just a moment...`.

If you already verified in a browser, export the complete `Cookie` header and
set it for Stash or the CLI:

```sh
export BOYFRIENDTV_COOKIES='cf_clearance=...; age_verified=...; PHPSESSID=...'
```

The cookie must include the age-verification/`cf_clearance` values; the
`rta_terms_accepted` cookie alone is not enough. A residential proxy in a
country that does not require age verification also works:

```sh
export BOYFRIENDTV_PROXY='http://user:pass@host:port'
```

The exported header is stored in the shared persistent cookie jar (see
[docs/COOKIES.md](https://github.com/xeanalyth/xscrape/blob/main/docs/COOKIES.md)), so later scrapes reuse it without re-exporting.

The standard `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables (upper or lower
case) are used when `BOYFRIENDTV_PROXY` is unset. `NO_PROXY` is honoured.
`curl_cffi` is used when installed; otherwise the scraper falls back to
`curl`/`urllib`.

### Solver (FlareSolverr / Byparr)

See [the solver guide](https://github.com/xeanalyth/xscrape/blob/main/docs/FLARESOLVERR.md) for solver setup and
shared behaviour.

A proxy in a non-gated country avoids the age gate but Cloudflare usually
answers it with a JavaScript challenge. On a blocked or gated response the
scraper retries through the configured solver at
`BOYFRIENDTV_FLARESOLVERR_URL` / `FLARESOLVERR_URL` (default
`http://flaresolverr:8191/v1`, or `http://byparr:8191/v1` when
`USE_SOLVER=byparr`), forwarding the configured proxy to the solver.

In FlareSolverr mode (the default) the Stash scraper and yt-dlp plugin use
separate named sessions (`BOYFRIENDTV_FLARESOLVERR_SESSION`, default
`boyfriendtv` for Stash and `boyfriendtv-ytdlp` for yt-dlp) so a concurrent
Stash scrape and downloader run cannot drive the same browser tab and crash it.
Each session stays warm on its own: solving the challenge the first time takes
roughly 80 seconds, then later requests for that client return in seconds.
Byparr is stateless, so it skips named sessions and sends the proxy as
`X-Proxy-*` headers. The script scraper's solver window defaults to 120 seconds,
so an unattended cold scrape can complete; override it in milliseconds with
`BOYFRIENDTV_FLARESOLVERR_TIMEOUT_MS`. Warming is still the fastest option
after a solver restart or when the clearance expires:

```sh
python3 boyfriendtv_scraper.py --warm '<site>/videos/<id>/<slug>/'
```

The scraper and extractor check `sessions.list` and reuse a live session,
tolerate a concurrent create of the same name, and recreate a session once
when FlareSolverr reports a crashed tab, closed browser or lost connection.

The Scrape Orchestrator plugin's preview has a separate 45-second deadline
(`timeout_seconds` in its `priority.toml`), so raise that as well if you expect
the first cold solve to happen inside a preview.

The yt-dlp plugin uses the same session and timeout variable, and warms it as
part of a normal download.

## Actions

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes `/videos/<id>/<slug>/` and `/embed/<id>/` pages. |
| `sceneByName` | Searches `/searchgate/?q=...&contenttype=1`. |
| `sceneByQueryFragment` | Accepts a scene URL or a title. |
| `sceneByFragment` | Same inputs as `sceneByQueryFragment`. |
| `performerByURL` | Scrapes `/pornstars/<slug>/` and `/creators/<slug>/`. |
| `performerByName` | Searches `/searchgate/?q=...&contenttype=3`. |
| `performerByFragment` | Accepts a performer URL or a name. |

A miss or a blocked fetch returns `{}` (or `[]` for search actions) so Stash
batches continue; the CLI prints the underlying error to stderr.

## CLI

```bash
python3 boyfriendtv_scraper.py scene "<site>/videos/<id>/<slug>/"
python3 boyfriendtv_scraper.py search "white bull"
python3 boyfriendtv_scraper.py performer "<site>/pornstars/<name>-<id>/"
python3 boyfriendtv_scraper.py batch urls.txt --out scenes.jsonl
python3 boyfriendtv_scraper.py --warm "<site>/videos/<id>/<slug>/"
```

## yt-dlp

The plugin reads the signed `<source>`/`sources` entries from the player and
returns MP4 and HLS formats. Because the URLs are signed per request, the
plugin always fetches the page first.

```bash
yt-dlp "<site>/videos/<id>/<slug>/"
```

If the age gate is active, pass the same cookie jar you use in the browser:

```bash
yt-dlp --cookies cookies.txt "<site>/videos/<id>/..."
```

The extractor retries blocked requests through FlareSolverr using its own
named session, so it can warm that session without colliding with a concurrent
Stash scrape. A session stays warm for that client only; the other client
reuses its own session or solves cold once.

## Tests

```bash
python3 -m pytest boyfriendtv/tests -q
```

Fixtures are archived scene, performer and search pages and the tests never
touch the network. The archived scene page is the full pre-gate markup used to
validate the JSON-LD and player parsing.

## Limitations

- Australian egresses hit the mandatory age-verification gate; a verified
  cookie or a non-gated proxy is required. The shared proxy is non-gated but
  Cloudflare challenges it, so the FlareSolverr session must be warm before a
  Stash scrape can finish inside the 60-second limit.
- Some mirror domains use the same markup; only the domains listed in the YAML
  are routed to this scraper.
- The site has no studio/channel field on a scene page and no group/gallery
  actions.

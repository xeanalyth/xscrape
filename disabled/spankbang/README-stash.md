# SpankBang Stash scraper

Metadata scraper for [Stash](https://stashapp.cc) for **spankbang.com** scenes,
performers and channels, plus a standalone Python CLI.

## Files

| File | Purpose |
| --- | --- |
| `spankbang.yml` | Stash scraper definition (script action for every query type). |
| `spankbang_scraper.py` | Standalone CLI, batch scraper and Stash script scraper. |
| `manifest` | Stash package manifest for the installable scraper. |
| `tests/test_spankbang_stash.py` | Offline tests for parsing and every Stash action. |
| `tests/fixtures/` | Recorded SpankBang pages and autocomplete HTML. |

Install `spankbang.yml` and `spankbang_scraper.py` **together** in Stash's
scrapers directory (`~/.stash/scrapers/`, or the host directory mounted at
`/root/.stash/scrapers/` in Docker). If you keep the script elsewhere, change
the `script:` paths in the YAML to an absolute path.

## Cloudflare: why this is a script scraper

SpankBang currently answers plain HTTP clients with a Cloudflare challenge.
`curl` gets `HTTP 403` / "Just a moment...". Python's `urllib` happened to pass
from the host during one test, but it is not reliable and fails through the
SOCKS proxy, so the YAML works around this with
`driver: useSurf: true`.

That is **not appropriate for this Stash installation**: the running Stash
container (`stashapp/stash`) does not contain the optional `surf` browser
driver, so `useSurf` would fail. This scraper therefore uses **curl_cffi TLS
impersonation** and needs no browser, Chrome driver or CDP.

This Stash container also reaches the internet through a SOCKS5 proxy and does
not ship `curl`, so `curl_cffi` is the only supported path there. Install it in
the Python that Stash uses:

```bash
# Docker (repeat after recreating the container)
docker exec -it stash python3 -m pip install curl_cffi

# Bare-metal Stash
python3 -m pip install curl_cffi
```

If `curl_cffi` is missing, the scraper tries a normal request once and then
returns a clear "install curl_cffi" error instead of a bare 403. When Stash is
behind a SOCKS proxy (as in the container used for verification), it reports
the install hint immediately because plain `urllib` cannot use SOCKS.
`curl_cffi` supports SOCKS and normalises `socks5://` to `socks5h://` so the
proxy resolves the hostname. The impersonation target defaults to `chrome`;
override it with `SPANKBANG_IMPERSONATE` (for example `chrome124`) if
Cloudflare changes its fingerprinting. Only a `Referer` header is added:
overriding the rest of the browser headers while impersonating Chrome caused
403s during testing.

Cloudflare can also challenge the proxy exit IP itself. If `curl_cffi` is
installed but pages still return "Just a moment...", use a different proxy
(`SPANKBANG_PROXY`); that is an IP/reputation/TLS-fingerprint issue, not a
parser issue. Note that on this host even the Amsterdam proxy is challenged
for SpankBang, so direct egress is not a reliable workaround.

## Actions

| Stash action | Behaviour |
| --- | --- |
| `sceneByURL` | Scrapes a video page. Accepts `/video/`, `/play` and `/embed/` URLs, including `spankbang.party`, `.studio`, `.site` and `.porn`. |
| `sceneByName` | Searches `/s/<query>/` and returns selectable scene results. |
| `sceneByQueryFragment` | Scrapes the URL chosen from the search results. |
| `sceneByFragment` | Extracts a scene id from downloader file names (`[63pfb]`, `63pfb_Title`) or searches by title, then fetches the full page. |
| `performerByURL` | Scrapes `/pornstar/`, `/channel/` and `/creator/` pages. |
| `performerByName` | Uses SpankBang's search-suggestion endpoint (`/api/search/search_bar_suggest`) and falls back to the alphabetical index. |
| `performerByFragment` | Scrapes a performer URL, or searches by name when no URL is present. |

## Fields

Scenes: title, details, date, image (upscaled to `w:9999`), URL, studio
(channel), performers (pornstars linked from the video tag list), tags and
duration.

Performers/channels: name, URL, image, country, ethnicity, hair colour, height
(cm), weight (kg), and details (the performer bio, or a stats summary for
channels with no bio).

## Fields not available

- SpankBang exposes an age, not a birthdate, so `birthdate` is not set.
- There is no structured aliases, measurements, tattoos or piercings field on
  the public performer page. Some of this may appear in the free-text bio, which
  is stored in `details`.
- Channels are creator/studio pages rather than people. They are still exposed
  through `performerByURL`/`performerByFragment` because Stash has no separate
  "channel" entity; scenes use the channel as `studio`.

## Standalone CLI

```bash
# Scene from URL or id
python3 spankbang_scraper.py scene 'https://spankbang.com/<id>/video/<slug>'
python3 spankbang_scraper.py scene 63pfb

# Search by title
python3 spankbang_scraper.py search 'Riley Reid'

# Performer/channel from URL, or search by name
python3 spankbang_scraper.py performer 'https://spankbang.com/<id>/pornstar/<name>/'
python3 spankbang_scraper.py performer 'https://spankbang.com/<id>/channel/<name>/'
python3 spankbang_scraper.py performers riley

# Many scenes: one URL/id per line, write JSONL
python3 spankbang_scraper.py batch urls.txt --out scenes.jsonl
```

Every command prints JSON. `--stash <action>` reads a JSON fragment on stdin and
writes JSON on stdout, which is how Stash invokes the script.

### Proxy

Requests inherit the standard `HTTPS_PROXY`/`HTTP_PROXY`/`ALL_PROXY` variables
by default, because porn sites should not be scraped from the household IP.
`NO_PROXY`/`no_proxy` is honoured for environment-derived proxies. Set
`SPANKBANG_PROXY` to override just this scraper, or `SPANKBANG_PROXY=direct`
(or `SPANKBANG_USE_GLOBAL_PROXY=0`) to force a direct connection. `curl_cffi`
handles HTTP(S) and SOCKS proxies; `socks5://` is rewritten to `socks5h://`
so the proxy does DNS.

### FlareSolverr fallback

If the normal impersonated request is challenged, the scraper can retry
through a local [FlareSolverr](https://github.com/FlareSolverr/FlareSolverr)
browser. Enable it with `SPANKBANG_FLARESOLVERR_URL=http://flaresolverr:8191/v1`
(or `FLARESOLVERR_URL`); the bundled `spankbang.yml` already sets this for the
Docker deployment. The request to FlareSolverr bypasses the outbound proxy, but
the proxy from `_proxy()` is passed to FlareSolverr so the site itself is still
fetched through the Amsterdam proxy.

Tune the browser budget with `SPANKBANG_FLARESOLVERR_TIMEOUT` (milliseconds,
default `45000`). Solving a challenge can take 30-90 seconds, so the default
caps the wait at roughly 45 seconds plus overhead; raise it if you would
rather wait longer for a chance of success. Stash has no script timeout, so a
failed fallback delays that scrape by up to the configured budget. Remove the
env lines from `spankbang.yml` (or unset the variable) to disable it.

## Tests

```bash
python3 -m pytest spankbang/tests -q
```

The tests are offline and cover scene/performer/channel parsing, search-result
parsing, autocomplete results, file-name id extraction, Cloudflare detection,
every Stash action and the existing yt-dlp plugin suite.

## Limitations

- SpankBang and Cloudflare change their markup/challenges without notice.
- Cloudflare may require updating `curl_cffi` or `SPANKBANG_IMPERSONATE` over
  time. The optional FlareSolverr fallback is the only browser-based path; it
  is slow and can still fail if Cloudflare keeps challenging the proxy exit.
- Search relevance is controlled by SpankBang; filename searches use exact,
  then prefix, then first-result matching.
- SpankBang is an adult site (18+). Respect its terms of service and avoid
  aggressive request rates.
